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

"""Structured JSON formatter for application logs with Airflow run context.

Every log line is enriched with ``dag_id``, ``run_id``, ``task_id``,
and any ``extra={...}`` fields passed to the logger call, so that
Loki / Grafana can filter and group logs by DAG run.
"""

from __future__ import annotations

import json
import logging
import os


class JsonFormatter(logging.Formatter):
    """Formats ``LogRecord`` as a single-line JSON object.

    Automatically pulls ``AIRFLOW_CTX_*`` env vars for run context enrichment.
    """

    _STD_ATTRS: frozenset[str] = frozenset(
        {
            "args",
            "asctime",
            "created",
            "exc_info",
            "exc_text",
            "filename",
            "funcName",
            "levelname",
            "levelno",
            "lineno",
            "module",
            "msecs",
            "message",
            "msg",
            "name",
            "pathname",
            "process",
            "processName",
            "relativeCreated",
            "stack_info",
            "thread",
            "threadName",
        }
    )

    def format(self, record: logging.LogRecord) -> str:
        payload: dict = {
            "timestamp": self.formatTime(record, self.datefmt),
            "logger": record.name,
            "level": record.levelname,
            "message": record.getMessage(),
        }

        # ── Airflow run context (from env vars — always available in tasks) ──
        for key, env in (
            ("dag_id", "AIRFLOW_CTX_DAG_ID"),
            ("run_id", "AIRFLOW_CTX_DAG_RUN_ID"),
            ("task_id", "AIRFLOW_CTX_TASK_ID"),
        ):
            if v := os.environ.get(env, ""):
                payload[key] = v

        # ── Per-call ``extra={...}`` fields ───────────────────────────
        extra = {k: v for k, v in record.__dict__.items() if k not in self._STD_ATTRS}
        payload.update(extra)

        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)

        return json.dumps(payload, ensure_ascii=False)
