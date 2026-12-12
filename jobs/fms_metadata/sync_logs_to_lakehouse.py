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

"""Sync pipeline JSONL logs → LakeHouse S3 bucket, then prune old files.

- Copies ``.data/logs/**/*.jsonl`` (older than 1 hour) to
  ``s3://pipeline-logs/{dag_id}/{run_id}/{task_id}.jsonl``.
- Deletes local ``.jsonl`` files older than 7 days after upload.
"""

from __future__ import annotations

import logging
import os
import time

from datetime import UTC, datetime, timedelta

from entsoe_pipeline import get_buckets_config
from entsoe_pipeline.config.paths import LOGS_DIR
from entsoe_pipeline.lakehouse.core.s3_tree_builder import get_s3_client
from entsoe_pipeline.logger import setup_logging

logger = logging.getLogger("entsoe_pipeline.jobs.fms_metadata.sync_logs")

_MIN_AGE_SECONDS = 3600
_MAX_AGE_DAYS = 7


def _iter_jsonl_files(base_dir: str, min_age_seconds: int) -> list[str]:
    now = time.time()
    candidates: list[str] = []
    for dirpath, _dirnames, filenames in os.walk(base_dir):
        for fn in filenames:
            if (
                fn.endswith(".jsonl")
                and now - os.path.getmtime(os.path.join(dirpath, fn)) >= min_age_seconds
            ):
                candidates.append(os.path.join(dirpath, fn))
    return candidates


def sync_logs() -> dict[str, int]:
    bucket = get_buckets_config().s3_pipeline_logs_bucket
    client = get_s3_client()
    logs_root = str(LOGS_DIR)

    files = _iter_jsonl_files(logs_root, _MIN_AGE_SECONDS)
    if not files:
        logger.info("No stale .jsonl files to sync.")
        return {"uploaded": 0, "deleted": 0, "errors": 0}

    logger.info("Syncing %d log files → s3://%s/ …", len(files), bucket)
    uploaded = deleted = errors = 0
    cutoff = datetime.now(tz=UTC) - timedelta(days=_MAX_AGE_DAYS)

    for local_path in files:
        s3_key = os.path.relpath(local_path, logs_root)
        try:
            client.upload_file(local_path, bucket, s3_key)
            uploaded += 1
        except Exception:
            logger.exception("Upload failed: %s", local_path)
            errors += 1
            continue

        try:
            if datetime.fromtimestamp(os.path.getmtime(local_path), tz=UTC) < cutoff:
                os.remove(local_path)
                deleted += 1
        except OSError:
            logger.exception("Delete failed: %s", local_path)
            errors += 1

    logger.info(
        "Sync done: %d uploaded, %d deleted, %d errors.", uploaded, deleted, errors
    )
    return {"uploaded": uploaded, "deleted": deleted, "errors": errors}


def main() -> None:
    setup_logging()
    result = sync_logs()
    if result["errors"]:
        raise RuntimeError(f"Log sync finished with {result['errors']} error(s)")


if __name__ == "__main__":
    main()
