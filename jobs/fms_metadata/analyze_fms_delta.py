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

"""Phase 1: download FMS log CSVs ONCE, compare with DB, find dirty folders.

This job runs ONCE per environment, produces a tiny JSON file listing only
the folders that need crawling. The parallel crawl tasks read that file and
work without any pandas overhead.

Memory: ~400 MB (one env) vs ~7 GB (18× copies before the fix).
"""

from __future__ import annotations

import argparse
import json
import logging
import time

import pandas as pd

from sqlalchemy import create_engine, select

from entsoe_pipeline import EntsoePipelineError, get_classifier_config
from entsoe_pipeline.api.client import create_fms_client
from entsoe_pipeline.api.ls_fms import list_folder_raw_items
from entsoe_pipeline.config.paths import DIRTY_FOLDERS_DIR
from entsoe_pipeline.db import build_metadata, get_db_url
from entsoe_pipeline.fms_metadata.core.fms_metadata_delta import (
    parse_db_timestamp,
    parse_log_timestamp,
    resolve_exact_fms_folder,
    strip_extension,
)
from entsoe_pipeline.fms_metadata.utils.overview_parser import get_domain_folders
from entsoe_pipeline.logger import setup_logging

logger = logging.getLogger("entsoe_pipeline.jobs.fms_metadata.analyze_delta")

_MAX_LOG_MB = 100


def find_dirty_folders(
    env: str,
    is_test: bool = False,
    target_domain: str = "ALL",
) -> list[dict[str, str]]:
    """Download FMS logs, compare with DB, return dirty folder leafs."""
    config = get_classifier_config()
    domains = config.domain_order
    if is_test:
        domains = [
            d for d in domains if d in {"Load", "Generation", "OtherMarketInformation"}
        ]
    if target_domain.lower() not in ("all", "legacy"):
        domains = [d for d in domains if d.lower() == target_domain.lower()]

    active_folders: list[str] = []
    folder_to_domain: dict[str, str] = {}
    for domain in domains:
        for folder in get_domain_folders(domain, env):
            active_folders.append(folder)
            folder_to_domain[folder] = domain

    if not active_folders:
        logger.info("No active folders for env=%s.", env)
        return []

    logger.info(
        "Resolved %d active folders across %d domains.",
        len(active_folders),
        len(domains),
    )

    client = create_fms_client(env)
    _guard_log_sizes(client)

    t0 = time.time()
    df_std = client.download_single_file(folder="", filename="Export_log_r3.csv")
    df_oce = client.download_single_file(folder="", filename="Export_oce_log_r3.csv")
    logger.info(
        "Downloaded logs: std=%d rows, oce=%d rows (%.1fs)",
        len(df_std),
        len(df_oce),
        time.time() - t0,
    )

    engine = create_engine(get_db_url())
    db_meta = build_metadata()
    fms_files_t = db_meta.tables["fms_files"]
    fms_folders_t = db_meta.tables["fms_folders"]

    db_files = _load_db_files(engine, fms_files_t, fms_folders_t, env)
    folder_crawled_at = _load_folder_state(engine, fms_folders_t, env)

    dirty: dict[str, list[str]] = {}
    for folder in active_folders:
        if not folder_crawled_at.get(folder):
            logger.info("Folder %r was never crawled — marking dirty.", folder)
            dirty.setdefault(folder, []).append(folder)

    _scan_log(df_std, db_files, active_folders, dirty)
    _scan_log(df_oce, db_files, active_folders, dirty, use_folder_name_col=True)

    engine.dispose()

    entries: list[dict[str, str]] = []
    for parent_folder, leaf_paths in sorted(dirty.items()):
        for leaf_path in leaf_paths:
            entries.append(
                {
                    "env": env,
                    "parent_folder": parent_folder,
                    "leaf_path": leaf_path,
                    "domain": folder_to_domain.get(parent_folder, "Legacy"),
                }
            )

    logger.info("Dirty: %d parent folders → %d leaf paths.", len(dirty), len(entries))
    return entries


def _guard_log_sizes(client: object) -> None:
    root_items = list_folder_raw_items(client, folder_name="", root_dir="TP_export")
    root_files = {item["name"]: item for item in root_items if item.get("name")}
    limit = _MAX_LOG_MB * 1024 * 1024
    for name in ("Export_log_r3.csv", "Export_oce_log_r3.csv"):
        info = root_files.get(name, {})
        size = info.get("sizes", {}).get("original", {}).get("bytes", 0)
        if size > limit:
            raise EntsoePipelineError(
                f"FMS log {name!r} is {size / 1024**2:.1f} MB (limit {_MAX_LOG_MB} MB)."
            )


def _load_db_files(engine, fms_files_t, fms_folders_t, env: str) -> dict[str, dict]:
    with engine.connect() as conn:
        rows = conn.execute(
            select(fms_files_t.c.name, fms_files_t.c.last_updated, fms_files_t.c.xxhash)
            .join(fms_folders_t, fms_folders_t.c.id == fms_files_t.c.folder_id)
            .where(fms_folders_t.c.environment == env.lower())
        ).fetchall()
    return {
        strip_extension(r[0]): {
            "last_updated": parse_db_timestamp(r[1]),
            "xxhash": r[2],
        }
        for r in rows
    }


def _load_folder_state(engine, fms_folders_t, env: str) -> dict[str, object]:
    with engine.connect() as conn:
        rows = conn.execute(
            select(fms_folders_t.c.folder_path, fms_folders_t.c.crawled_at).where(
                fms_folders_t.c.environment == env.lower()
            )
        ).fetchall()
    return {str(r[0]).strip("/").split("/")[-1]: r[1] for r in rows}


def _scan_log(
    df: pd.DataFrame,
    db_files: dict,
    active_folders: list[str],
    dirty: dict,
    use_folder_name_col: bool = False,
) -> None:
    records: list[dict] = []
    for _, row in df.iterrows():
        file_name = row.get("file_name")
        if not file_name or pd.isna(file_name):
            continue
        if use_folder_name_col:
            folder_name = row.get("folder_name")
            if (
                not folder_name
                or pd.isna(folder_name)
                or folder_name not in active_folders
            ):
                continue
            matched = folder_name
        else:
            matched = next((f for f in active_folders if f in file_name), None)
        if not matched:
            continue
        ts = parse_log_timestamp(row.get("max_update_time(UTC)"))
        if ts is not None:
            records.append({"file_name": file_name, "folder_name": matched, "ts": ts})

    records.sort(key=lambda r: r["ts"], reverse=True)
    consecutive = 0
    for rec in records:
        db = db_files.get(strip_extension(rec["file_name"]))
        if not db or db["last_updated"] is None or rec["ts"] > db["last_updated"]:
            dirty.setdefault(rec["folder_name"], []).append(
                resolve_exact_fms_folder(rec["folder_name"], rec["file_name"])
            )
            consecutive = 0
        else:
            consecutive += 1
        if consecutive >= 3:
            break


def main() -> None:
    setup_logging()
    p = argparse.ArgumentParser(
        description="Analyse FMS delta logs → dirty-folder list"
    )
    p.add_argument("--env", required=True, choices=["IOP", "PROD"])
    p.add_argument("--test", action="store_true")
    p.add_argument("--domain", default="ALL")
    args = p.parse_args()

    logger.info("=== DELTA ANALYSIS  %s ===", args.env)
    entries = find_dirty_folders(args.env, is_test=args.test, target_domain=args.domain)

    DIRTY_FOLDERS_DIR.mkdir(parents=True, exist_ok=True)
    out = DIRTY_FOLDERS_DIR / f"{args.env.lower()}.json"
    out.write_text(json.dumps(entries, indent=2, ensure_ascii=False), encoding="utf-8")
    logger.info("Wrote %d dirty entries → %s", len(entries), out)


if __name__ == "__main__":
    main()
