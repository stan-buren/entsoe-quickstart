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

"""ENTSO-E Data Pipeline Logging Configuration Module.

Provides centralized, package-scoped logging configurations ensuring structured
and machine-readable outputs without polluting the global root logger namespace.

Logs are written to two destinations:
- stdout (terminal/container logs)
- JSONL file at LOGS_DIR (for Promtail → Loki → Grafana pipeline)

The log file is named ``{job_name}-YYYY-MM-DD-HHMMSS.jsonl`` where ``job_name``
is auto-detected from ``sys.argv[0]`` (the calling script's filename without extension).
"""

from __future__ import annotations

import logging
import sys
from datetime import datetime
from pathlib import Path

from entsoe_pipeline.config.paths import LOGS_DIR
from entsoe_pipeline.logger.core.json_formatter import JsonFormatter

# =============================================================================
# PUBLIC INTERFACES (Logger Instantiation & Configuration)
# =============================================================================


def setup_logging(
    level: int = logging.INFO,
    use_json: bool = False,
    job_name: str | None = None,
) -> None:
    """Configures the package-level logger named 'entsoe_pipeline'.

    Attaches a standard stdout stream handler and sets either a structured
    human-readable text formatter or a machine-readable JSON formatter. Also
    writes JSONL logs to ``LOGS_DIR/{job_name}-YYYY-MM-DD-HHMMSS.jsonl``.

    Args:
        level: The logging severity threshold (e.g., logging.INFO).
        use_json: If True, uses the JsonFormatter; otherwise uses a clean text format.
        job_name: Name of the calling job. Auto-detected from ``sys.argv[0]`` if omitted.
    """
    logger = logging.getLogger("entsoe_pipeline")
    logger.setLevel(level)

    # Auto-detect job name from the calling script
    if job_name is None:
        job_name = Path(sys.argv[0]).stem

    # Prevent adding handlers multiple times upon repeated initialization calls
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)

        if use_json:
            formatter = JsonFormatter()
        else:
            formatter = logging.Formatter(
                fmt="%(asctime)s | %(levelname)s | %(name)s | %(message)s"
            )

        handler.setFormatter(formatter)
        logger.addHandler(handler)

        # File handler — structured JSON logs for Promtail → Loki → Grafana
        try:
            LOGS_DIR.mkdir(parents=True, exist_ok=True)
            log_filename = LOGS_DIR / f"{job_name}-{datetime.now():%Y-%m-%d-%H%M%S}.jsonl"
            file_handler = logging.FileHandler(str(log_filename))
            file_handler.setFormatter(JsonFormatter())
            file_handler.setLevel(level)
            logger.addHandler(file_handler)
        except (PermissionError, OSError) as exc:
            # Fall back to stdout-only if log directory is unwritable
            # (e.g. Docker volume mount created by root)
            logger.warning(
                "Cannot write log file to %s: %s. Logging to stdout only.",
                LOGS_DIR, exc,
            )

        # Crucial: Stop logs from bubbling up to the Root Logger.
        # This isolates our pipeline logging from verbose third-party dependencies.
        logger.propagate = False
