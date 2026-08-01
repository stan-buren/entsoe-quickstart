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

"""DAG: ENTSO-E Global FMS Metadata Catalog Refresh  (OOM-safe v2).

Four-phase pipeline:

1. **prepare**      — preflight checks + regenerate ``overview.yml``
2. **analyze_delta** — download FMS log CSVs ONCE per env, find dirty
                      folders, write to ``.data/dirty_folders/<env>.json``
3. **crawl**        — 18 lightweight parallel tasks (one per domain×env).
                      Each reads the JSON, crawls only its dirty leaves.
                      **No pandas, no log download, no fetchall().**
4. **finalize**     — rebuild global catalog sizes and reports
"""

from datetime import datetime, timedelta

from airflow import DAG
from airflow.providers.standard.operators.bash import BashOperator

DOMAINS = [
    "Load",
    "Generation",
    "Transmission",
    "Market",
    "Balancing",
    "Outages",
    "Operations",
    "OtherMarketInformation",
    "Legacy",
]
ENVIRONMENTS = ["IOP", "PROD"]

default_args = {
    "owner": "stan-buren",
    "retries": 2,
    "retry_delay": timedelta(minutes=5),
}

with DAG(
    dag_id="refresh_fms_metadata",
    default_args=default_args,
    description="Global FMS metadata catalog refresh (OOM-safe — delta analysis runs once)",
    schedule="@weekly",
    start_date=datetime(2026, 7, 30),
    catchup=False,
    tags=["entsoe", "metadata"],
):
    # ── Phase 1: prepare ─────────────────────────────────────────────
    prepare = BashOperator(
        task_id="prepare",
        bash_command="cd /opt/airflow && uv run python jobs/refresh_fms_metadata.py --phase prepare",
    )

    # ── Phase 2: delta analysis (ONE per env — downloads logs ONCE) ──
    analyze_tasks = []
    for env in ENVIRONMENTS:
        task = BashOperator(
            task_id=f"analyze_delta_{env.lower()}",
            bash_command=(
                f"cd /opt/airflow && uv run python jobs/fms_metadata/analyze_fms_delta.py "
                f"--env {env}"
            ),
        )
        analyze_tasks.append(task)

    # ── Phase 3: lightweight parallel crawls ─────────────────────────
    crawl_tasks = []
    for env in ENVIRONMENTS:
        for domain in DOMAINS:
            task = BashOperator(
                task_id=f"crawl_{env.lower()}_{domain.lower()}",
                bash_command=(
                    f"cd /opt/airflow && uv run python jobs/fms_metadata/crawl_dirty_folder.py "
                    f"--env {env} --domain {domain}"
                ),
            )
            crawl_tasks.append(task)

    # ── Phase 4: finalize ────────────────────────────────────────────
    finalize = BashOperator(
        task_id="finalize",
        bash_command="cd /opt/airflow && uv run python jobs/refresh_fms_metadata.py --phase finalize",
    )

    prepare >> analyze_tasks
    for a in analyze_tasks:
        a >> crawl_tasks
    for c in crawl_tasks:
        c >> finalize
