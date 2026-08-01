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

"""DAG: ENTSO-E Staging — CSV Landing Zone to Apache Iceberg.

Reads pending CSV files from the S3 landing zone and executes Iceberg MERGE
operations into transaction-safe staging tables, domain by domain.
"""

from datetime import datetime, timedelta

from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import DAG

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
