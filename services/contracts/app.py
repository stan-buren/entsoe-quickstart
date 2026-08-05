"""Data Contracts documentation site — PROD ENTSO-E TP_export catalog + Docs browser."""

from __future__ import annotations

import yaml

from collections import OrderedDict
from pathlib import Path
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from jinja2 import Template

from docs_parser import load_all_docs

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
    pubs = [_enrich(pid, dict(SCHEMAS[pid])) for pid in ids if pid in SCHEMAS and pid in SIZE_MAP]
    if pubs:
        DOMAIN_PUBS[domain] = pubs
        DOMAIN_TOTALS[domain] = {
            "count": len(pubs),
            "files": sum(p["_files"] for p in pubs),
            "size_mb": sum(p["_size_mb"] for p in pubs),
        }

def _build_columns(pub):
    return [{**c, "_example_short": str(c.get("example", ""))[:60]} for c in pub.get("columns", [])]

with open(HERE / "templates" / "index.html") as f:
    TEMPLATE = Template(f.read())

DOCS_CACHE = load_all_docs()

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
    )
