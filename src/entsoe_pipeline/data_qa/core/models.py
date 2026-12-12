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

"""Data Quality data structures — CheckResult and DQReport.

Pure dataclasses. No logic, no Spark, no I/O.
Reusable across any data quality pipeline.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class CheckResult:
    """Result of a single data quality check.

    Attributes:
        name: Human-readable check name from YAML config.
        passed: True if the check succeeded.
        tier: 0 (pre-Spark), 1 (in-Spark), 2 (post-ingestion).
        severity: 'critical', 'warning', or 'info'.
        message: Human-readable one-liner describing the result.
        details: Arbitrary key-value diagnostics (null counts, sample keys, etc.).
    """

    name: str
    passed: bool
    tier: int
    severity: str
    message: str
    details: dict = field(default_factory=dict)


@dataclass
class DQReport:
    """Aggregate report for all checks executed in a single DQ run.

    Attributes:
        checks: List of individual check results.
        table_name: Target table being validated.
    """

    checks: list[CheckResult]
    table_name: str = ""

    @property
    def has_criticals(self) -> bool:
        """True if any critical-severity check failed."""
        return any(not c.passed and c.severity == "critical" for c in self.checks)

    @property
    def failed(self) -> list[CheckResult]:
        """All failed checks, sorted by severity then name."""
        return sorted(
            [c for c in self.checks if not c.passed],
            key=lambda c: (
                {"critical": 0, "warning": 1, "info": 2}.get(c.severity, 99),
                c.name,
            ),
        )

    @property
    def passed_count(self) -> int:
        return sum(1 for c in self.checks if c.passed)

    @property
    def total_count(self) -> int:
        return len(self.checks)

    @property
    def summary(self) -> str:
        """One-line summary: '14/17 checks passed — 1 CRITICAL'."""
        criticals = sum(
            1 for c in self.checks if not c.passed and c.severity == "critical"
        )
        base = f"{self.passed_count}/{self.total_count} checks passed"
        return f"{base} — {criticals} CRITICAL" if criticals else base

    def format_report(self) -> str:
        """Multi-line formatted report for logging."""
        lines = [
            f"Data Quality Report: {self.table_name}",
            f"  {self.summary}",
            "",
        ]
        if self.failed:
            lines.append("  FAILED CHECKS:")
            for c in self.failed:
                icon = {"critical": "🛑", "warning": "⚠️", "info": "ℹ️"}.get(
                    c.severity, "?"
                )
                lines.append(f"    {icon} [{c.severity}] {c.name}: {c.message}")
        else:
            lines.append("  ✅ All checks passed.")
        return "\n".join(lines)
