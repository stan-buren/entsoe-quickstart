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

"""Data Contracts documentation site — PROD ENTSO-E TP_export catalog + Docs browser."""

from __future__ import annotations

from collections import OrderedDict
from pathlib import Path

import yaml

from docs_parser import load_all_docs
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from jinja2 import Template


def _load_dq_checks():
    """Parse data_quality.yml into structured categories for the DQ tab."""
    dq_path = HERE / "config" / "data_quality.yml"
    if not dq_path.exists():
        return []
    config = yaml.safe_load(dq_path.read_text())
    checks = config.get("checks", [])

    # Group checks by category inferred from the YAML ordering
    categories = [
        ("1. Structural — File Integrity", []),
        ("2. Schema — Types & Formats", []),
        ("3. Completeness — Missing Data", []),
        ("4. Uniqueness — Duplicates", []),
        ("5. Volume — Row Counts & Anomalies", []),
        ("6. Consistency — Cross-Field Validation", []),
    ]
    cat_idx = 0
    cat_map = {}
    for check in checks:
        name = check.get("name", "")
        # Map known checks to categories
        if name in ("file_not_empty", "header_matches_schema", "column_count_stable"):
            cat_idx = 0
        elif name in (
            "csv_types_match_schema",
            "decimal_separator_consistent",
            "date_in_expected_range",
        ):
            cat_idx = 1
        elif name in (
            "required_columns_not_null",
            "key_columns_not_null",
            "null_ratio_within_threshold",
        ):
            cat_idx = 2
        elif name in ("unique_business_keys", "no_fully_duplicate_rows"):
            cat_idx = 3
        elif name in ("row_count_not_zero", "volume_anomaly", "empty_increment"):
            cat_idx = 4
        elif name in ("filename_matches_content_date", "single_publication_per_file"):
            cat_idx = 5

        tier_label = {0: "Pre-Spark", 1: "In-Spark", 2: "Post-MERGE"}.get(
            check.get("tier", 1), "?"
        )
        severity = check.get("severity", "info")

        # Extract SQL if present
        sql = check.get("sql", "")
        expect = check.get("expect", {})
        cfg = check.get("config", {})

        categories[cat_idx][1].append(
            {
                "name": check.get("name", ""),
                "description": check.get("description", ""),
                "tier": check.get("tier", 1),
                "tier_label": tier_label,
                "severity": severity,
                "type": check.get("type", ""),
                "sql": sql.strip() if sql else "",
                "expect": expect,
                "config": cfg,
            }
        )

    # Remove empty categories
    return [(title, items) for title, items in categories if items]


HERE = Path(__file__).parent

with open(HERE / "config" / "entsoe_fms_schemas.yml") as f:
    SCHEMAS = yaml.safe_load(f)["publications"]
with open(HERE / "data" / "prod_tp_export.yml") as f:
    SIZES = yaml.safe_load(f)["folders"]
with open(HERE / "config" / "entsoe_metadata_db_schema.yml") as f:
    DB_SCHEMA = yaml.safe_load(f)["tables"]
with open(HERE / "data" / "overview.yml") as f:
    OVERVIEW = yaml.safe_load(f)

with open(HERE / "data" / "iseberg_schemas_registry.json") as f:
    import json

    ICEBERG_SCHEMAS = json.load(f)

SIZE_MAP = {f["name"].replace("/TP_export/", "").rstrip("/"): f for f in SIZES}


def _enrich(pub_id, pub):
    s = SIZE_MAP.get(pub_id, {})
    pub["_id"] = pub_id
    pub["_files"] = s.get("files_count", 0)
    pub["_size_mb"] = s.get("raw_size_mb", 0)
    parts = pub_id.rsplit("_", 1)
    pub["_version"] = parts[1] if len(parts) == 2 and parts[1].startswith("r") else "-"
    return pub


prod = OVERVIEW["environments"]["Prod"]
tp = next(r for r in prod["root_directories"] if r["name"] == "TP_export")

DOMAIN_PUBS = OrderedDict()
DOMAIN_TOTALS = {}
for domain, ids in tp["domains"].items():
    pubs = [
        _enrich(pid, dict(SCHEMAS[pid]))
        for pid in ids
        if pid in SCHEMAS and pid in SIZE_MAP
    ]
    if pubs:
        DOMAIN_PUBS[domain] = pubs
        DOMAIN_TOTALS[domain] = {
            "count": len(pubs),
            "files": sum(p["_files"] for p in pubs),
            "size_mb": sum(p["_size_mb"] for p in pubs),
        }


def _build_columns(pub):
    return [
        {**c, "_example_short": str(c.get("example", ""))[:60]}
        for c in pub.get("columns", [])
    ]


with open(HERE / "templates" / "index.html") as f:
    TEMPLATE = Template(f.read())

DOCS_CACHE = load_all_docs()
DQ_CHECKS = _load_dq_checks()

app = FastAPI()
app.mount("/static", StaticFiles(directory=str(HERE / "static")), name="static")


@app.get("/", response_class=HTMLResponse)
def index():
    return TEMPLATE.render(
        domain_pubs=DOMAIN_PUBS,
        domain_totals=DOMAIN_TOTALS,
        total_pubs=sum(len(v) for v in DOMAIN_PUBS.values()),
        db_tables=DB_SCHEMA,
        iceberg_schemas=ICEBERG_SCHEMAS,
        build_columns=_build_columns,
        docs=DOCS_CACHE,
        adrs=[d for d in DOCS_CACHE if d["type"] == "ADR"],
        postmortems=[d for d in DOCS_CACHE if d["type"] == "Postmortem"],
        rcas=[d for d in DOCS_CACHE if d["type"] == "RCA"],
        dq_checks=DQ_CHECKS,
    )
