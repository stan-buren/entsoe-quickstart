"""Data Contracts documentation site — PROD ENTSO-E TP_export catalog.

Reads entsoe_fms_schemas.yml + prod_tp_export.yml + overview.yml
and renders an interactive catalog at contracts.stan-buren.ru.
Grouped by domain, sorted by ENTSO-E's official publication order.
"""

from __future__ import annotations

import yaml

from collections import OrderedDict
from pathlib import Path
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from jinja2 import Template

HERE = Path(__file__).parent

# ── Load data once at startup ──────────────────────────────────────────────
with open(HERE / "config" / "entsoe_fms_schemas.yml") as f:
    SCHEMAS = yaml.safe_load(f)["publications"]

with open(HERE / "data" / "prod_tp_export.yml") as f:
    SIZES = yaml.safe_load(f)["folders"]

with open(HERE / "config" / "entsoe_metadata_db_schema.yml") as f:
    DB_SCHEMA = yaml.safe_load(f)["tables"]

with open(HERE / "data" / "overview.yml") as f:
    OVERVIEW = yaml.safe_load(f)

# ── Cross-reference: size data ─────────────────────────────────────────────
SIZE_MAP: dict[str, dict] = {}
for folder in SIZES:
    name = folder["name"].replace("/TP_export/", "").rstrip("/")
    SIZE_MAP[name] = folder


def _enrich(pub_id: str, pub: dict) -> dict:
    size = SIZE_MAP.get(pub_id, {})
    pub["_id"] = pub_id
    pub["_files"] = size.get("files_count", 0)
    pub["_size_mb"] = size.get("raw_size_mb", 0)
    # Extract version: EnergyPrices_12.1.D_r3.1 → r3.1
    parts = pub_id.rsplit("_", 1)
    pub["_version"] = parts[1] if len(parts) == 2 and parts[1].startswith("r") else "-"
    return pub


# ── Group by domain using overview.yml order ───────────────────────────────
prod = OVERVIEW["environments"]["Prod"]
tp = next(r for r in prod["root_directories"] if r["name"] == "TP_export")

DOMAIN_PUBS: OrderedDict[str, list[dict]] = OrderedDict()
DOMAIN_TOTALS: dict[str, dict] = {}  # files, size for each domain

for domain, pub_ids in tp["domains"].items():
    pubs = []
    for pub_id in pub_ids:
        if pub_id in SCHEMAS and pub_id in SIZE_MAP:
            pubs.append(_enrich(pub_id, dict(SCHEMAS[pub_id])))
    if pubs:
        DOMAIN_PUBS[domain] = pubs
        DOMAIN_TOTALS[domain] = {
            "files": sum(p["_files"] for p in pubs),
            "size_mb": sum(p["_size_mb"] for p in pubs),
            "count": len(pubs),
        }


def _build_columns(pub: dict) -> list[dict]:
    cols = []
    for c in pub.get("columns", []):
        col = dict(c)
        col["_example_short"] = str(col.get("example", ""))[:60]
        cols.append(col)
    return cols


with open(HERE / "templates" / "index.html") as f:
    TEMPLATE = Template(f.read())

app = FastAPI()


@app.get("/", response_class=HTMLResponse)
def index():
    return TEMPLATE.render(
        domain_pubs=DOMAIN_PUBS,
        domain_totals=DOMAIN_TOTALS,
        total_pubs=sum(len(v) for v in DOMAIN_PUBS.values()),
        db_tables=DB_SCHEMA,
        build_columns=_build_columns,
    )
