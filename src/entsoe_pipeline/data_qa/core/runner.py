# Copyright 2026 Stanislav Burundukov
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Declarative Data Quality Runner.

Reads checks from config/data_quality.yml, executes them against a Spark
DataFrame, and returns a DQReport.

Domain-agnostic. One runner for all 15 ENTSO-E publications.
Supports 8 check types: sql, groupby_duplicate_check, duplicate_row_check,
null_columns, decimal_separator_check, schema_type_check, plus Tier 0/2 stubs.
"""

from __future__ import annotations

import logging

from pathlib import Path
from typing import Any

import yaml

from pyspark.sql import DataFrame, SparkSession, functions as F

from entsoe_pipeline.config.paths import PROJECT_ROOT
from entsoe_pipeline.data_qa.core.models import CheckResult, DQReport

logger = logging.getLogger(__name__)

DEFAULT_CONFIG = PROJECT_ROOT / "config" / "data_quality.yml"

# Numeric Spark types that should NOT contain comma decimals
_NUMERIC_TYPES = {
    "DoubleType",
    "FloatType",
    "DecimalType",
    "IntegerType",
    "LongType",
    "ShortType",
    "ByteType",
}


class DQRunner:
    """Executes declarative data quality checks from a YAML config.

    Usage:
        runner = DQRunner(spark, "ActualTotalLoad_6.1.A", keys=["MapCode"], df=df,
                          expected_column_count=42)
        report = runner.run()
        if report.has_criticals:
            raise PipelineAbortError(report.format_report())
    """

    _HANDLERS: dict[str, str] = {
        "groupby_duplicate_check": "_handle_groupby_dupes",
        "duplicate_row_check": "_handle_duplicate_rows",
        "null_columns": "_handle_null_columns",
        "sql": "_handle_sql",
        "decimal_separator_check": "_handle_decimal_separator",
        "schema_type_check": "_handle_schema_types",
    }

    def __init__(
        self,
        spark: SparkSession,
        table_name: str,
        keys: list[str],
        df: DataFrame,
        config_path: str | Path = "",
        expected_column_count: int = 0,
    ):
        self.spark = spark
        self.table_name = table_name
        self.keys = keys
        self.df = df
        self.expected_column_count = expected_column_count
        self.config_path = Path(config_path) if config_path else DEFAULT_CONFIG

        self._view_name = f"__dq_source_{table_name.replace('.', '_')}"
        self.df.createOrReplaceTempView(self._view_name)

    # ── Public API ──────────────────────────────────────────────────────

    def run(self) -> DQReport:
        """Execute all Tier 1 checks from the YAML config."""
        if not self.config_path.exists():
            logger.warning(
                "DQ config not found: %s — skipping all checks", self.config_path
            )
            return DQReport(checks=[], table_name=self.table_name)

        config = yaml.safe_load(self.config_path.read_text())
        check_defs = config.get("checks", [])

        results: list[CheckResult] = []
        for check_def in check_defs:
            tier = check_def.get("tier", 1)
            if tier != 1:
                continue  # Tier 0 and Tier 2 handled elsewhere

            try:
                result = self._execute_one(check_def)
                results.append(result)
                icon = "✅" if result.passed else "❌"
                logger.info("DQ %s [%s] %s", icon, result.name, result.message)
            except Exception as exc:
                logger.exception("DQ check '%s' threw", check_def.get("name"))
                results.append(
                    CheckResult(
                        name=check_def.get("name", "unknown"),
                        passed=False,
                        tier=tier,
                        severity=check_def.get("severity", "critical"),
                        message=f"Check execution error: {exc}",
                    )
                )

        return DQReport(checks=results, table_name=self.table_name)

    def cleanup(self) -> None:
        """Drop the temporary SQL view."""
        try:
            self.spark.catalog.dropTempView(self._view_name)
        except Exception:
            pass

    # ── Internal: dispatch ──────────────────────────────────────────────

    def _execute_one(self, check: dict) -> CheckResult:
        check_type = check.get("type", "")
        handler = self._HANDLERS.get(check_type)

        if handler:
            return getattr(self, handler)(check)

        return CheckResult(
            name=check.get("name", "unknown"),
            passed=True,
            tier=1,
            severity="warning",
            message=f"No handler for type '{check_type}' — skipped",
        )

    # ── Generic SQL result comparison ───────────────────────────────────

    @staticmethod
    def _compare_expect(actual_value, expected_str: str) -> bool:
        """Compare actual vs expected value with operator prefix.

        Supported operators: ">", ">=", "<", "<=", "==", "!=".
        Bare numbers and strings are compared with ==.
        """
        expected_str = str(expected_str).strip()

        for op, fn in [
            (">=", lambda a, e: a >= e),
            ("<=", lambda a, e: a <= e),
            ("!=", lambda a, e: a != e),
            (">", lambda a, e: a > e),
            ("<", lambda a, e: a < e),
            ("==", lambda a, e: a == e),
        ]:
            if expected_str.startswith(op):
                try:
                    return fn(actual_value, float(expected_str[len(op) :]))
                except (ValueError, TypeError):
                    return fn(str(actual_value), expected_str[len(op) :].strip())

        # Bare value — exact match
        try:
            return actual_value == float(expected_str)
        except (ValueError, TypeError):
            return str(actual_value) == expected_str

    # ── Handlers ────────────────────────────────────────────────────────

    def _handle_groupby_dupes(self, check: dict) -> CheckResult:
        """RCA-001: duplicate business keys via groupBy + count > 1."""
        keys = self.keys or check.get("keys", [])
        if not keys:
            return CheckResult(
                name=check["name"],
                passed=True,
                tier=1,
                severity="info",
                message="No keys defined — skipping duplicate check",
            )

        dupes = self.df.groupBy(keys).count().filter(F.col("count") > 1)
        dupe_count = dupes.count()
        passed = dupe_count == 0

        details: dict[str, Any] = {"duplicate_groups": dupe_count, "keys": keys}
        if not passed and dupe_count <= 5:
            details["sample"] = [str(r) for r in dupes.limit(3).collect()]

        return CheckResult(
            name=check["name"],
            passed=passed,
            tier=1,
            severity=check.get("severity", "warning"),
            message=(
                f"{dupe_count} duplicate key groups found"
                if not passed
                else "All keys unique"
            ),
            details=details,
        )

    def _handle_duplicate_rows(self, check: dict) -> CheckResult:
        """Check for fully duplicate rows (entire row repeated)."""
        total = self.df.count()
        unique = self.df.distinct().count()
        dupes = total - unique
        return CheckResult(
            name=check["name"],
            passed=dupes == 0,
            tier=1,
            severity=check.get("severity", "warning"),
            message=f"{dupes} fully duplicate rows" if dupes else "All rows unique",
            details={"total_rows": total, "unique_rows": unique, "duplicates": dupes},
        )

    def _handle_null_columns(self, check: dict) -> CheckResult:
        """Check null counts for key columns or required columns."""
        # If 'required' flag is set, resolve from schema config
        columns: list[str]
        if check.get("required"):
            try:
                from entsoe_pipeline.config.config_loader import get_fms_schemas_config

                schemas = get_fms_schemas_config()
                pub = schemas.publications.get(self.table_name.rsplit(".", 1)[-1], {})
                pub_cols = (
                    getattr(pub, "columns", {}) if hasattr(pub, "columns") else {}
                )
                columns = [
                    c.csv_name
                    for c in pub_cols.values()
                    if getattr(c, "required", False)
                ]
                if not columns:
                    columns = self.keys
            except Exception:
                columns = self.keys
        else:
            columns = check.get("columns", self.keys)

        null_counts: dict[str, int] = {}
        for col in columns:
            if col in self.df.columns:
                null_counts[col] = self.df.filter(F.col(col).isNull()).count()

        max_allowed = check.get("max_nulls", 0)
        offenders = {k: v for k, v in null_counts.items() if v > max_allowed}
        passed = len(offenders) == 0

        return CheckResult(
            name=check["name"],
            passed=passed,
            tier=1,
            severity=(
                "critical"
                if check.get("fail_on_null") and not passed
                else check.get("severity", "warning")
            ),
            message=(
                "No nulls in required columns"
                if passed
                else f"Nulls found: {offenders}"
            ),
            details={"null_counts": null_counts, "max_allowed": max_allowed},
        )

    def _handle_sql(self, check: dict) -> CheckResult:
        """Execute a SQL query against the registered source view.

        Supports:
          - {source} → temporary view name
          - {key_0}, {key_1}, ... → business key columns
          - Dynamic expect injection for column_count_stable
        """
        sql = check["sql"]
        sql = sql.replace("{source}", self._view_name)

        # Inject business key placeholders
        for i, key in enumerate(self.keys):
            sql = sql.replace(f"{{key_{i}}}", key)

        result_df = self.spark.sql(sql)
        row = result_df.collect()[0].asDict()

        # Resolve expect block (may be injected dynamically)
        expect = dict(check.get("expect", {}))

        # Dynamic: column_count_stable
        if check.get("name") == "column_count_stable" and self.expected_column_count:
            expect["actual_columns"] = f"== {self.expected_column_count}"

        # Dynamic: row_count_not_zero
        if check.get("name") == "row_count_not_zero" and "total_rows" in row:
            pass  # handled via standard expect comparison below

        if not expect:
            return CheckResult(
                name=check["name"],
                passed=True,
                tier=1,
                severity=check.get("severity", "info"),
                message="No expect block — skipped comparison",
                details=row,
            )

        failed: list[str] = []
        for col, expected in expect.items():
            actual = row.get(col)
            if actual is None and col not in row:
                failed.append(f"{col}: column not found in SQL result")
                continue
            if not self._compare_expect(actual, str(expected)):
                failed.append(f"{col}: actual={actual}, expected={expected}")

        passed = len(failed) == 0
        return CheckResult(
            name=check["name"],
            passed=passed,
            tier=1,
            severity=check.get("severity", "warning"),
            message="OK" if passed else "; ".join(failed),
            details=row,
        )

    def _handle_decimal_separator(self, check: dict) -> CheckResult:
        """Check numeric columns for comma-as-decimal-separator (European format)."""
        # Find numeric columns in DataFrame
        numeric_cols = [c for c, t in self.df.dtypes if t in _NUMERIC_TYPES]

        if not numeric_cols:
            return CheckResult(
                name=check["name"],
                passed=True,
                tier=1,
                severity="info",
                message="No numeric columns to check",
            )

        comma_counts: dict[str, int] = {}
        for col in numeric_cols:
            comma_counts[col] = self.df.filter(
                F.col(col).cast("string").rlike(r"^[0-9]+,[0-9]+$")
            ).count()

        total_comma_rows = sum(comma_counts.values())
        passed = total_comma_rows == 0

        return CheckResult(
            name=check["name"],
            passed=passed,
            tier=1,
            severity=check.get("severity", "warning"),
            message=(
                f"{total_comma_rows} rows with comma decimal in {len(numeric_cols)} numeric columns"
                if not passed
                else "No comma decimals found"
            ),
            details={"per_column": comma_counts, "numeric_columns": numeric_cols},
        )

    def _handle_schema_types(self, check: dict) -> CheckResult:
        """Check numeric columns for unparseable string values.

        Attempts CAST to DOUBLE for each numeric column. If more than
        fallback_string_ratio fraction of rows fail the cast, the check fails.
        """
        numeric_cols = [c for c, t in self.df.dtypes if t in _NUMERIC_TYPES]
        if not numeric_cols:
            return CheckResult(
                name=check["name"],
                passed=True,
                tier=1,
                severity="info",
                message="No numeric columns to check",
            )

        cfg = check.get("config", {})
        threshold = cfg.get("fallback_string_ratio", 0.01)
        total_rows = self.df.count()

        offenders: dict[str, dict] = {}
        for col in numeric_cols:
            failed_count = self.df.filter(
                F.col(col).isNotNull() & F.col(col).cast("double").isNull()
            ).count()

            ratio = failed_count / total_rows if total_rows > 0 else 0
            if ratio > threshold:
                offenders[col] = {
                    "failed_count": failed_count,
                    "ratio": round(ratio, 4),
                    "threshold": threshold,
                }

        passed = len(offenders) == 0
        return CheckResult(
            name=check["name"],
            passed=passed,
            tier=1,
            severity=check.get("severity", "warning"),
            message=(
                f"Type mismatch in {len(offenders)} columns: {list(offenders.keys())}"
                if not passed
                else "All numeric columns parse cleanly"
            ),
            details={"offenders": offenders, "total_rows": total_rows},
        )
