"""DAG: ENTSO-E Staging — CSV Landing Zone to Apache Iceberg.

Reads pending CSV files from the S3 landing zone and executes Iceberg MERGE
operations into transaction-safe staging tables, domain by domain.
"""

from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.bash import BashOperator

default_args = {
    "owner": "stan-buren",
    "retries": 2,
    "retry_delay": timedelta(minutes=10),
}

with DAG(
    dag_id="staging",
    default_args=default_args,
    description="Landing zone CSV to Apache Iceberg staging tables",
    schedule="@daily",
    start_date=datetime(2026, 7, 30),
    catchup=False,
    tags=["entsoe", "staging"],
):
    ingest_to_lakehouse = BashOperator(
        task_id="ingest_to_lakehouse",
        bash_command="cd /opt/airflow && uv run python jobs/staging/ingest_landing_csv_to_lakehouse.py",
    )
