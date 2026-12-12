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

"""Landing → Staging merge orchestrator with data quality gate.

This is the single entry point that replaces the direct call to
merge_dataframe_into_table(). It runs DQ checks, deduplicates,
and only then executes MERGE.

RCA-001: Prevents MERGE_CARDINALITY_VIOLATION by detecting and
removing duplicate business keys before the Iceberg MERGE.
"""

from __future__ import annotations

import logging

from pyspark.sql import DataFrame, SparkSession

from entsoe_pipeline.config.config_loader import get_fms_schemas_config
from entsoe_pipeline.data_qa.core.models import DQReport
from entsoe_pipeline.data_qa.core.runner import DQRunner
from entsoe_pipeline.lakehouse.core.merge_to_iseberg import merge_dataframe_into_table

logger = logging.getLogger(__name__)


def merge_landing_to_staging(
    spark: SparkSession,
    df: DataFrame,
    table_name: str,
    keys: list[str],
    *,
    skip_dq: bool = False,
    deduplicate: bool = True,
) -> DQReport:
    """Validate, deduplicate, and merge a DataFrame into an Iceberg table.

    Three-phase pipeline:
      1. DQ CHECK  — run data quality checks from config/data_quality.yml
      2. DEDUPLICATE — drop duplicate rows by business keys (if deduplicate=True)
      3. MERGE     — execute MERGE INTO via Iceberg

    Args:
        spark: Active SparkSession.
        df: Source DataFrame to merge.
        table_name: Fully qualified Iceberg table name.
        keys: Business key columns for MERGE ON condition.
        skip_dq: If True, skip DQ checks entirely (emergency bypass).
        deduplicate: If True, call dropDuplicates(subset=keys) before MERGE.

    Returns:
        DQReport with check results. Check report.has_criticals before
        proceeding — if True, the caller should abort the pipeline.

    Raises:
        ValueError: If keys list is empty.
    """
    if not keys:
        raise ValueError(f"Cannot merge into '{table_name}' with empty keys list.")

    # ── Phase 1: Data Quality Checks ────────────────────────────────
    report = DQReport(checks=[], table_name=table_name)

    if skip_dq:
        logger.warning("DQ checks SKIPPED for '%s' (skip_dq=True).", table_name)
    else:
        # Resolve expected column count from SSOT schema
        expected_cols = len(df.columns)  # fallback: current DataFrame
        try:
            schemas = get_fms_schemas_config()
            pub = schemas.publications.get(table_name.rsplit(".", 1)[-1])
            if pub and pub.columns:
                expected_cols = len(pub.columns)
        except Exception:
            pass

        runner = DQRunner(
            spark,
            table_name,
            keys,
            df,
            expected_column_count=expected_cols,
        )
        report = runner.run()
        logger.info("DQ [%s]: %s", table_name, report.summary)

        if report.failed:
            for c in report.failed:
                logger.warning(
                    "DQ FAILED [%s] %s: %s",
                    c.severity,
                    c.name,
                    c.message,
                )

        if report.has_criticals:
            logger.error(
                "DQ GATE BLOCKED '%s': %d critical failures. MERGE ABORTED.",
                table_name,
                sum(1 for c in report.failed if c.severity == "critical"),
            )
            runner.cleanup()
            return report

        runner.cleanup()

    # ── Phase 2: Deduplication (RCA-001) ─────────────────────────────
    if deduplicate and keys:
        logger.info("Deduplicating '%s' by keys: %s", table_name, keys)
        df = df.dropDuplicates(subset=keys)
    elif deduplicate:
        logger.info("No keys — skipping deduplication for '%s'", table_name)

    # ── Phase 3: MERGE ───────────────────────────────────────────────
    logger.info("Executing MERGE INTO '%s'...", table_name)
    merge_dataframe_into_table(spark, df, table_name, keys)
    logger.info("MERGE completed for '%s'.", table_name)

    return report
