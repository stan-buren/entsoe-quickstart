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

"""Phase 2: lightweight folder crawler — no pandas, no log download.

Each Airflow task runs this script for ONE domain. It reads the
dirty-folder list produced by ``analyze_fms_delta.py``, filters to its
assigned domain, and crawls only those leaf paths.

Memory per task: ~80 MB (no pandas, no fetchall).
"""

from __future__ import annotations

import argparse
import json
import logging

from sqlalchemy import create_engine, func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from entsoe_pipeline.api.client import create_fms_client
from entsoe_pipeline.config.paths import DIRTY_FOLDERS_DIR
from entsoe_pipeline.db import build_metadata, get_db_url
from entsoe_pipeline.fms_metadata.utils.crawler import crawl_metadata_folder
from entsoe_pipeline.logger import setup_logging

logger = logging.getLogger("entsoe_pipeline.jobs.fms_metadata.crawl_dirty_folder")


def crawl_one_leaf(env: str, parent_folder: str, leaf_path: str, domain: str) -> bool:
    """Crawl a single FMS folder leaf and atomically upsert its files into Postgres."""
    logger.info(
        "Crawling leaf: %s  (parent=%s, domain=%s)", leaf_path, parent_folder, domain
    )

    client = create_fms_client(env)
    engine = create_engine(get_db_url())
    db_meta = build_metadata()
    fms_files_t = db_meta.tables["fms_files"]
    fms_folders_t = db_meta.tables["fms_folders"]

    parent_path = f"/TP_export/{parent_folder}/"
    api_counter = [0]

    with engine.begin() as conn:
        row = conn.execute(
            select(fms_folders_t.c.id).where(
                fms_folders_t.c.environment == env.lower(),
                fms_folders_t.c.folder_path == parent_path,
            )
        ).fetchone()
        if row:
            folder_id = row[0]
        else:
            result = conn.execute(
                fms_folders_t.insert().values(
                    environment=env.lower(),
                    domain=domain,
                    folder_path=parent_path,
                    item_count=0,
                    original_bytes=0,
                    compressed_bytes=0,
                )
            )
            folder_id = result.inserted_primary_key[0]

    try:
        leaf_files = crawl_metadata_folder(
            client=client,
            folder=leaf_path,
            root_files_by_name={},
            api_counter=api_counter,
            env=env,
            root_dir="TP_export",
        )
    except Exception:
        logger.exception("Crawl failed for leaf %r — skipping.", leaf_path)
        return False

    if not leaf_files:
        logger.info("Leaf %r returned 0 files.", leaf_path)
        return False

    upsert_data = [
        {
            "file_id": f["file_id"],
            "folder_id": folder_id,
            "name": f["name"],
            "original_bytes": f["sizes"]["original"]["bytes"],
            "compressed_bytes": f["sizes"]["compressed"]["bytes"],
            "last_updated": f["last_updated"],
            "xxhash": f["xxhash"],
        }
        for f in leaf_files
    ]
    insert_stmt = pg_insert(fms_files_t).values(upsert_data)
    upsert_stmt = insert_stmt.on_conflict_do_update(
        index_elements=[fms_files_t.c.file_id],
        set_={
            "folder_id": insert_stmt.excluded.folder_id,
            "name": insert_stmt.excluded.name,
            "original_bytes": insert_stmt.excluded.original_bytes,
            "compressed_bytes": insert_stmt.excluded.compressed_bytes,
            "last_updated": insert_stmt.excluded.last_updated,
            "xxhash": insert_stmt.excluded.xxhash,
        },
    )
    with engine.begin() as conn:
        conn.execute(upsert_stmt)

    with engine.begin() as conn:
        agg = conn.execute(
            select(
                func.count(fms_files_t.c.file_id),
                func.sum(fms_files_t.c.original_bytes),
                func.sum(fms_files_t.c.compressed_bytes),
            ).where(fms_files_t.c.folder_id == folder_id)
        ).fetchone()
        conn.execute(
            fms_folders_t.update()
            .where(fms_folders_t.c.id == folder_id)
            .values(
                item_count=agg[0] or 0,
                original_bytes=agg[1] or 0,
                compressed_bytes=agg[2] or 0,
            )
        )

    logger.info(
        "Leaf %r: %d files upserted, %d API calls.",
        leaf_path,
        len(leaf_files),
        api_counter[0],
    )
    engine.dispose()
    return True


def main() -> None:
    setup_logging()
    p = argparse.ArgumentParser(description="Crawl one dirty FMS leaf folder.")
    p.add_argument("--env", required=True, choices=["IOP", "PROD"])
    p.add_argument("--domain", required=True, help="Domain name (e.g. Load, Market).")
    p.add_argument(
        "--parent", help="Parent folder of a single --leaf (single-leaf mode)."
    )
    p.add_argument(
        "--leaf", help="Crawl only this leaf path instead of a whole domain."
    )
    args = p.parse_args()

    if args.leaf:
        if not args.parent:
            p.error("--leaf requires --parent")
        ok = crawl_one_leaf(
            env=args.env,
            parent_folder=args.parent,
            leaf_path=args.leaf,
            domain=args.domain,
        )
        raise SystemExit(0 if ok else 1)

    source = DIRTY_FOLDERS_DIR / f"{args.env.lower()}.json"
    if not source.exists():
        logger.info("No dirty-folder file at %s — nothing to crawl.", source)
        return

    all_entries: list[dict[str, str]] = json.loads(source.read_text(encoding="utf-8"))

    from entsoe_pipeline.fms_metadata.utils.overview_parser import get_domain_folders

    domain_folders: set[str] = set(get_domain_folders(args.domain, args.env))
    mine = [
        e
        for e in all_entries
        if e["env"] == args.env and e["parent_folder"] in domain_folders
    ]

    if not mine:
        logger.info("Domain %r has no dirty folders — skipping.", args.domain)
        return

    logger.info(
        "Crawling %d dirty leaf(s) for domain=%s env=%s.",
        len(mine),
        args.domain,
        args.env,
    )

    processed = 0
    for entry in mine:
        if crawl_one_leaf(
            env=entry["env"],
            parent_folder=entry["parent_folder"],
            leaf_path=entry["leaf_path"],
            domain=args.domain,
        ):
            processed += 1

    if processed:
        engine = create_engine(get_db_url())
        with engine.connect() as conn:
            conn.execute(text("ANALYZE fms_files;"))
            conn.commit()
        engine.dispose()

    logger.info("Done: %d leaf(s) processed for domain=%s.", processed, args.domain)


if __name__ == "__main__":
    main()
