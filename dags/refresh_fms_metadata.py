"""DAG: ENTSO-E Global FMS Metadata Catalog Refresh.

Three-phase pipeline:

1. **prepare** — preflight checks + regenerate ``overview.yml``
2. **crawl** — IOP and PROD environments in parallel, each crawling
   9 domains sequentially to stay within rate limits
3. **finalize** — rebuild global catalog sizes and reports
"""

from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.bash import BashOperator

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
    description="Global FMS metadata catalog refresh across IOP and PROD environments",
    schedule="@weekly",
    start_date=datetime(2026, 7, 30),
    catchup=False,
    tags=["entsoe", "metadata"],
):
    prepare = BashOperator(
        task_id="prepare",
        bash_command="cd /opt/airflow && uv run python jobs/refresh_fms_metadata.py --phase prepare",
    )

    crawl_tasks = []
    for env in ENVIRONMENTS:
        for domain in DOMAINS:
            task = BashOperator(
                task_id=f"crawl_{env.lower()}_{domain.lower()}",
                bash_command=(
                    f"cd /opt/airflow && uv run python jobs/refresh_fms_metadata.py "
                    f"--phase crawl --env {env} --domain {domain}"
                ),
            )
            crawl_tasks.append(task)

    finalize = BashOperator(
        task_id="finalize",
        bash_command="cd /opt/airflow && uv run python jobs/refresh_fms_metadata.py --phase finalize",
    )

    prepare >> crawl_tasks >> finalize
