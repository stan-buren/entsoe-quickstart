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

Provides centralized, package-scoped logging with structured JSON output.

Two destinations:
- **stdout** — human-readable text (captured by Airflow → visible in UI)
- **JSONL file** — ``.data/logs/dag_id={dag}/run_id={run}/task_id={task}.jsonl``
  for Promtail → Loki → Grafana

When running inside Airflow, ``AIRFLOW_CTX_*`` env vars are read automatically
to build the hierarchical path and enrich log lines with run context.
No DAG changes needed — Airflow sets these env vars for every task by default.
"""

from __future__ import annotations

import logging
import os
import sys

from datetime import datetime
from pathlib import Path

from entsoe_pipeline.config.paths import LOGS_DIR
from entsoe_pipeline.logger.core.json_formatter import JsonFormatter


def setup_logging(
    level: int = logging.INFO,
    use_json: bool = False,
    job_name: str | None = None,
) -> None:
    """Configure the ``entsoe_pipeline`` logger.

    Args:
        level: Logging threshold (``logging.INFO`` etc.).
        use_json: Use ``JsonFormatter`` for stdout too.
        job_name: Fallback for log file name outside Airflow.
    """
    logger = logging.getLogger("entsoe_pipeline")
    logger.setLevel(level)

    if job_name is None:
        job_name = Path(sys.argv[0]).stem

    if not logger.handlers:
        # ── stdout (Airflow captures this → visible in UI) ────────────
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(
            JsonFormatter()
            if use_json
            else logging.Formatter(
                "%(asctime)s | %(levelname)s | %(name)s | %(message)s"
            )
        )
        logger.addHandler(handler)

        # ── JSONL file for Promtail → Loki → Grafana ─────────────────
        _add_jsonl_handler(logger, level, job_name)

        # Don't propagate to root — stdout is already in Airflow UI.
        logger.propagate = False


def _add_jsonl_handler(logger: logging.Logger, level: int, job_name: str) -> None:
    """Create JSONL file handler with Airflow-aware path.

    Path when running in Airflow:
        ``.data/logs/dag_id={dag}/run_id={run}/task_id={task}.jsonl``

    Path outside Airflow (fallback):
        ``.data/logs/standalone/{job_name}-{timestamp}.jsonl``
    """
    dag_id = os.environ.get("AIRFLOW_CTX_DAG_ID", "")
    run_id = os.environ.get("AIRFLOW_CTX_DAG_RUN_ID", "")
    task_id = os.environ.get("AIRFLOW_CTX_TASK_ID", "")

    try:
        LOGS_DIR.mkdir(parents=True, exist_ok=True)

        if dag_id and run_id and task_id:
            # Airflow run — hierarchical path matching Airflow's own log structure
            run_dir = LOGS_DIR / f"dag_id={dag_id}" / f"run_id={run_id}"
            run_dir.mkdir(parents=True, exist_ok=True)
            log_path = run_dir / f"task_id={task_id}.jsonl"
        else:
            # Standalone run — flat fallback
            standalone = LOGS_DIR / "standalone"
            standalone.mkdir(parents=True, exist_ok=True)
            log_path = standalone / f"{job_name}-{datetime.now():%Y%m%d-%H%M%S}.jsonl"

        fh = logging.FileHandler(str(log_path))
        fh.setFormatter(JsonFormatter())
        fh.setLevel(level)
        logger.addHandler(fh)
    except (PermissionError, OSError) as exc:
        logger.warning("Cannot write log file: %s. Logging to stdout only.", exc)
