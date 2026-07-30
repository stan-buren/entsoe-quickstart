"""DAG: ENTSO-E Landing Zone — Metadata Preparation & Domain Sync.

Phase 1 — ``prepare_landing_ingestion``: discover overview metadata, compile directory
tree, and generate active domains configurations.

Phase 2 — ``ingest_my_entsoe_domains``: sync active ENTSO-E datasets from remote FMS
endpoints into the SeaweedFS S3 landing zone.
"""

from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.bash import BashOperator

default_args = {
    "owner": "stan-buren",
    "retries": 3,
    "retry_delay": timedelta(minutes=5),
}

with DAG(
    dag_id="landing",
    default_args=default_args,
    description="Metadata preparation and landing zone sync for active ENTSO-E domains",
    schedule="@daily",
    start_date=datetime(2026, 7, 30),
    catchup=False,
    tags=["entsoe", "landing"],
):
    prepare_ingestion = BashOperator(
        task_id="prepare_ingestion",
        bash_command="cd /opt/airflow && uv run python jobs/landing/prepare_landing_ingestion.py",
    )

    ingest_domains = BashOperator(
        task_id="ingest_domains",
        bash_command="cd /opt/airflow && uv run python jobs/landing/ingest_my_entsoe_domains.py",
    )

    prepare_ingestion >> ingest_domains
