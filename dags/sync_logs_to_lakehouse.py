"""DAG: sync pipeline logs from local filesystem to LakeHouse S3 bucket.

Runs daily at 04:00 MSK (01:00 UTC).  Copies ``.data/logs/**/*.jsonl``
files older than 1 hour into ``s3://pipeline-logs/``, preserving the
``{dag_id}/{run_id}/{task_id}.jsonl`` directory structure.  Deletes
local logs older than 7 days after a successful sync.
"""

from datetime import datetime, timedelta

from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import DAG

with DAG(
    dag_id="sync_logs_to_lakehouse",
    default_args={"owner": "stan-buren", "retries": 1, "retry_delay": timedelta(minutes=10)},
    description="Daily sync of pipeline JSONL logs → S3 LakeHouse bucket",
    schedule="0 1 * * *",  # 01:00 UTC = 04:00 MSK
    start_date=datetime(2026, 8, 1),
    catchup=False,
    tags=["entsoe", "observability"],
):
    BashOperator(
        task_id="sync_logs",
        bash_command="cd /opt/airflow && uv run python jobs/fms_metadata/sync_logs_to_lakehouse.py",
    )
