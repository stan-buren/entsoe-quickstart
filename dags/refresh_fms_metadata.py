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

"""DAG: ENTSO-E Global FMS Metadata Catalog Refresh.

Airflow 3 TaskFlow rewrite with dynamic per-domain task groups.

Domain groups are discovered at DAG parse time from the FMS overview catalog
(paths come from ``config/paths.yml`` -> ``.data/fms_metadata/overview.yml``).
No hardcoded domain lists: when the prepare phase refreshes the catalog, the
dag-processor re-parses this file and new domains appear as new task groups
automatically.

Graph shape:

    prepare
      ├─> env_iop
      │     ├─> analyze_delta
      │     │     ├─> domains_Load:      load_plan -> crawl [leaf 1..N] (mapped)
      │     │     ├─> domains_Generation: load_plan -> crawl [leaf 1..N] (mapped)
      │     │     ├─> ...                 (one group per domain from overview.yml,
      │     │     │                        plus the Legacy catch-all group)
      │     │     ├─> domains_Market:    load_plan -> crawl (mapped, retries=0)
      │     │     └─> gate (ALL_DONE)
      │     └─> ...
      ├─> env_prod (same structure)
      └─> crawl_gate (ALL_DONE) -> finalize

Notes:
- A domain with no dirty leaves expands to zero crawl instances and shows as
  skipped - no branch operators needed.
- Market (multi-TB, historically the long pole) is isolated: retries=0, so a
  failure fails fast and does not block finalize.
- finalize uses trigger_rule=ALL_DONE: runs even if some leaves failed or
  everything was skipped (no-delta week).
"""

from __future__ import annotations

import os

from datetime import datetime, timedelta
from pathlib import Path

import yaml

from airflow.providers.standard.operators.empty import EmptyOperator
from airflow.sdk import TriggerRule, dag, task, task_group

# ---------------------------------------------------------------------------
# Parse-time configuration.
#
# Paths are read from config/paths.yml (the project SSOT for paths), and the
# domain catalog from the auto-generated FMS overview. Nothing is hardcoded:
# new domains appear in the UI as soon as the catalog is refreshed.
# ---------------------------------------------------------------------------

PROJECT_ROOT = Path(os.environ.get("AIRFLOW_HOME", "/opt/airflow"))

with (PROJECT_ROOT / "config" / "paths.yml").open(encoding="utf-8") as _f:
    _PATHS = yaml.safe_load(_f) or {}

OVERVIEW_YML = PROJECT_ROOT / _PATHS["OVERVIEW_YML"]
DIRTY_FOLDERS_DIR = PROJECT_ROOT / _PATHS["DIRTY_FOLDERS_DIR"]

LEGACY_DOMAIN = "Legacy"
MARKET_DOMAIN = "Market"
MARKET_RETRIES = 0
DEFAULT_RETRIES = 2
_FALLBACK_ENVIRONMENTS = ["IOP", "PROD"]


def _discover_env_domains() -> dict[str, list[str]]:
    """Read overview.yml at parse time: {ENV: sorted(domains)}.

    Always adds the Legacy catch-all group (folders the classifier does not
    map to any known domain land there).
    """
    if not OVERVIEW_YML.exists():
        return {}
    with OVERVIEW_YML.open(encoding="utf-8") as f:
        overview = yaml.safe_load(f) or {}
    env_domains: dict[str, list[str]] = {}
    for env_key, spec in (overview.get("environments") or {}).items():
        domains: set[str] = set()
        for root in spec.get("root_directories") or []:
            domains.update((root.get("domains") or {}).keys())
        domains.add(LEGACY_DOMAIN)
        env_domains[str(env_key).upper()] = sorted(domains)
    return env_domains


ENV_DOMAINS = _discover_env_domains()
ENVIRONMENTS = list(ENV_DOMAINS) or _FALLBACK_ENVIRONMENTS

default_args = {
    "owner": "stan-buren",
    "retries": DEFAULT_RETRIES,
    "retry_delay": timedelta(minutes=5),
}


@task.bash
def prepare() -> str:
    return (
        "cd /opt/airflow && uv run python jobs/refresh_fms_metadata.py --phase prepare"
    )


@task.bash
def analyze_delta(env: str) -> str:
    return (
        f"cd /opt/airflow && uv run python "
        f"jobs/fms_metadata/analyze_fms_delta.py --env {env}"
    )


@task.bash(trigger_rule=TriggerRule.ALL_DONE)
def finalize() -> str:
    return (
        "cd /opt/airflow && uv run python jobs/refresh_fms_metadata.py --phase finalize"
    )


@task.bash(
    map_index_template="{{ task.op_kwargs['domain'] }} :: {{ task.op_kwargs['leaf'] }}"
)
def crawl_leaf(env: str, domain: str, parent: str, leaf: str) -> str:
    """Crawl exactly one dirty leaf (single-leaf mode of crawl_dirty_folder.py)."""
    import shlex

    return (
        f"cd /opt/airflow && uv run python jobs/fms_metadata/crawl_dirty_folder.py "
        f"--env {env} --domain {shlex.quote(domain)} "
        f"--parent {shlex.quote(parent)} --leaf {shlex.quote(leaf)}"
    )


@task
def load_domain_plan(dirty_file: str, env: str, domain: str) -> list[dict]:
    """Return dirty leaves of one (env, domain) as crawl kwargs (runtime).

    Reads the delta JSON produced by analyze_delta. An empty result expands
    the downstream mapped crawl into zero instances (shown as skipped).
    """
    import json

    src = Path(dirty_file)
    if not src.exists():
        return []
    entries = json.loads(src.read_text(encoding="utf-8"))
    return [
        {"parent": e["parent_folder"], "leaf": e["leaf_path"]}
        for e in entries
        if str(e.get("env") or "").upper() == env.upper()
        and str(e.get("domain") or LEGACY_DOMAIN).lower() == domain.lower()
    ]


def make_domain_group(env: str, domain: str):
    """One task group per (env, domain) with mapped per-leaf crawl tasks."""
    dgid = f"domains_{domain}"

    @task_group(group_id=dgid, group_display_name=f"Domain: {domain}")
    def domain_group():
        plan = load_domain_plan(
            dirty_file=str(DIRTY_FOLDERS_DIR / f"{env.lower()}.json"),
            env=env,
            domain=domain,
        )
        # Market is the multi-TB heavy domain: fail fast, never block the rest.
        retries = MARKET_RETRIES if domain == MARKET_DOMAIN else DEFAULT_RETRIES
        crawl_leaf.override(task_id="crawl", retries=retries).partial(
            env=env, domain=domain
        ).expand_kwargs(plan)

    return domain_group()


def make_env_group(env: str, domains: list[str]):
    """One environment group (IOP / PROD) containing all domain groups."""
    gid = f"env_{env.lower()}"

    @task_group(group_id=gid, group_display_name=f"Environment: {env}")
    def env_group():
        t_analyze = analyze_delta(env=env)

        domain_groups = [make_domain_group(env, domain) for domain in domains]
        for dg in domain_groups:
            t_analyze >> dg

        gate = EmptyOperator(task_id="gate", trigger_rule=TriggerRule.ALL_DONE)
        if domain_groups:
            domain_groups >> gate
        else:
            t_analyze >> gate

    return env_group()


@dag(
    dag_id="refresh_fms_metadata",
    default_args=default_args,
    description="Global FMS metadata catalog refresh (Airflow 3 TaskFlow, per-domain groups from overview.yml)",
    schedule="@weekly",
    start_date=datetime(2026, 7, 30),
    catchup=False,
    max_active_tasks=4,
    max_active_runs=1,
    tags=["entsoe", "metadata"],
)
def entsoe_metadata_pipeline():
    t_prepare = prepare()

    crawl_gate = EmptyOperator(task_id="crawl_gate", trigger_rule=TriggerRule.ALL_DONE)
    t_finalize = finalize()

    for env in ENVIRONMENTS:
        env_grp = make_env_group(env, ENV_DOMAINS.get(env, []))
        t_prepare >> env_grp >> crawl_gate

    crawl_gate >> t_finalize


entsoe_metadata_pipeline()
