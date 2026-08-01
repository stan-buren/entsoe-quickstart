# Apache Airflow — Knowledge Base

> Last updated: 2026-08-01 after debugging DAG parse failures, logging architecture, and permissions.
> Based on: official Airflow 3.x docs, hands-on debugging of `refresh_fms_metadata` DAG.

## Architecture: Airflow 3.x

### Critical difference from 2.x

Airflow 3.x introduces **new required services**. A 3-service setup (postgres + scheduler + webserver) WILL NOT WORK.

### Required services (8 total)

| Service | Role | Notes |
|---|---|---|
| `postgres` | Metadata DB | PostgreSQL 14-18 supported |
| `redis` | Message broker | Required for CeleryExecutor |
| `airflow-init` | DB migrations + user creation | Runs once, exits |
| `airflow-api-server` | Web UI + REST API | Formerly `airflow webserver` |
| `airflow-scheduler` | Monitors DAGs, triggers tasks | |
| **`airflow-dag-processor`** | **Parses DAG files** | **NEW in 3.x — DAGs won't run without it** |
| **`airflow-worker`** | **Executes tasks** | **NEW — separate from scheduler** |
| **`airflow-triggerer`** | **Event loop for deferrable ops** | **NEW in 3.x** |

### Service startup order

```
postgres → healthy
redis → healthy
airflow-init → completed
  ↓
airflow-api-server + airflow-scheduler + airflow-dag-processor + airflow-triggerer
  ↓ (api-server healthy)
airflow-worker
```

## Docker Compose

### Official reference

```
https://github.com/apache/airflow/blob/main/airflow-core/docs/howto/docker-compose/docker-compose.yaml
```

### Key environment variables (Airflow 3.x)

```yaml
# EXECUTOR — CeleryExecutor (not LocalExecutor!)
AIRFLOW__CORE__EXECUTOR: CeleryExecutor

# AUTH — FAB, not SimpleAuthManager
AIRFLOW__CORE__AUTH_MANAGER: airflow.providers.fab.auth_manager.fab_auth_manager.FabAuthManager

# DATABASE — psycopg (psycopg3) is default driver
AIRFLOW__DATABASE__SQL_ALCHEMY_CONN: postgresql+psycopg://airflow:airflow@postgres/airflow

# CELERY — Redis as broker
AIRFLOW__CELERY__BROKER_URL: redis://:@redis:6379/0
AIRFLOW__CELERY__RESULT_BACKEND: db+postgresql+psycopg://airflow:airflow@postgres/airflow

# EXECUTION API — CRITICAL: this is how scheduler talks to worker
# ⚠️ The old name WORKFLOW_API_SERVER_URL does NOT work in 3.x
AIRFLOW__CORE__EXECUTION_API_SERVER_URL: 'http://airflow-api-server:8080/execution/'

# JWT — required for inter-service auth in 3.x
AIRFLOW__API_AUTH__JWT_SECRET: ${AIRFLOW__API_AUTH__JWT_SECRET}
AIRFLOW__API_AUTH__JWT_ISSUER: airflow
```

### Auth: FAB with FIXED password

```yaml
# In airflow-init service (runs once, creates user in DB):
environment:
  _AIRFLOW_DB_MIGRATE: 'true'
  _AIRFLOW_WWW_USER_CREATE: 'true'
  _AIRFLOW_WWW_USER_USERNAME: ${AIRFLOW_USERNAME:-stan-buren}
  _AIRFLOW_WWW_USER_PASSWORD: ${AIRFLOW_PASSWORD}
```

**Password survives restarts** — stored in PostgreSQL, not regenerated.
Do NOT use `SimpleAuthManager` for production/dev setups — it generates
random passwords on every clean DB init.

### .env file

```bash
AIRFLOW_UID=1000
AIRFLOW_USERNAME=stan-buren
AIRFLOW_PASSWORD=your-fixed-password-here
AIRFLOW__API_AUTH__JWT_SECRET=your-jwt-secret-here
```

### Volumes

```yaml
volumes:
  - ./dags:/opt/airflow/dags        # DAG files
  - ./logs:/opt/airflow/logs        # Task logs
  - ./config:/opt/airflow/config    # airflow.cfg
  - ./plugins:/opt/airflow/plugins  # Custom plugins
```

## Configuration

### Env var format

```
AIRFLOW__{SECTION}__{KEY}
```

Dots in section names → underscores:
```
[providers.some_provider] → AIRFLOW__PROVIDERS_SOME_PROVIDER__KEY
```

### Precedence (highest to lowest)

1. Environment variable (`AIRFLOW__X__Y`)
2. `_CMD` variant (shell command)
3. `_SECRET` variant (secrets backend)
4. `airflow.cfg`
5. Built-in defaults

## Database

### Supported versions

PostgreSQL: 14, 15, 16, 17, **18** ✅

### Default driver

`psycopg` (psycopg3) — both sync and async. Airflow auto-rewrites bare
`postgresql://` to `postgresql+psycopg://`.

### Our setup

```yaml
# postgres:18 — supported ✅
# Volume path: /var/lib/postgresql (NOT /var/lib/postgresql/data in postgres:18!)
image: postgres:18
volumes:
  - airflow_postgres_data:/var/lib/postgresql
```

## Common AI Provider

### What it is

`apache-airflow-providers-common-ai` 0.1.0 — native LLM/agent support in Airflow DAGs.
Built on Pydantic AI, supports 20+ model providers (OpenAI, Anthropic, DeepSeek, Ollama...).

### Install

```bash
pip install apache-airflow-providers-common-ai
```

Requires Airflow 3.0+.

### Key decorators

| Decorator | Purpose |
|---|---|
| `@task.llm` | Single LLM call, returns typed Pydantic model |
| `@task.agent` | Multi-step agent with tools (SQL, API, files) |
| `@task.llm_branch` | LLM decides which downstream task runs |
| `@task.llm_sql` | Text → SQL with AST validation via sqlglot |
| `@task.llm_file_analysis` | Analyze CSV/Parquet/JSON/images |
| `@task.llm_schema_compare` | Cross-DB schema drift detection |

### Toolsets

| Toolset | What it does |
|---|---|
| `SQLToolset` | list_tables, get_schema, query for any DbApiHook DB |
| `HookToolset` | Wraps ANY Airflow hook's methods as agent tools (350+ hooks) |
| `MCPToolset` | Connects to external MCP servers |
| `DataFusionToolset` | SQL over files in S3 |

### Durable Execution

```python
AgentOperator(
    task_id="analyst",
    durable=True,  # ← caches each step to S3
)
```
On retry, completed steps replay from cache in milliseconds. No double API billing.
Cache deleted after successful completion.

### Human-in-the-Loop

```python
AgentOperator(
    require_approval=True,
    approval_timeout=timedelta(hours=24),
    allow_modifications=True,
)
```

### Our use case: AI agent for ENTSO-E domain discovery

```python
@task.agent(
    llm_conn_id="deepseek_conn",
    system_prompt="You are a Data Integration Engineer...",
    toolsets=[
        HookToolset(HttpHook(...), allowed_methods=["run"]),
        SQLToolset(db_conn_id="postgres_default"),
    ],
)
def discover_new_domains():
    return "Check Transparency Platform for new domains..."
```

## Connections

### For LLM providers (Common AI Provider)

Four connection types:
- `pydanticai` — OpenAI, Anthropic, DeepSeek, Groq, Ollama...
- `pydanticai-azure` — Azure OpenAI
- `pydanticai-bedrock` — AWS Bedrock
- `pydanticai-vertex` — Google Vertex AI

### Setting up DeepSeek connection

Via environment variable (simplest, no UI needed):

```bash
export AIRFLOW_CONN_DEEPSEEK='{
    "conn_type": "pydanticai",
    "host": "https://api.deepseek.com",
    "password": "sk-your-deepseek-key"
}'
```

Then reference in DAG:
```python
@task.llm(llm_conn_id="deepseek_conn", ...)
```

Model format: `deepseek:deepseek-v4-pro`

### Connection storage options

1. **Env var** `AIRFLOW_CONN_{CONN_ID}` — NOT visible in UI (security feature)
2. Secrets backend (Vault, AWS SSM)
3. Database (via UI or CLI) — visible in UI

## SLA → Deadline Alerts (Airflow 3.x)

### Old SLA (DEPRECATED)

- Checks AFTER DAG finishes
- If DAG never finishes → SLA never checked ❌
- Uses `sla_miss_callback`

### New Deadline Alerts (USE THIS)

- Checks DURING execution, every 5 seconds (`scheduler_heartbeat_sec`)
- Fires callback IMMEDIATELY when deadline expires
- Does NOT wait for DAG to finish

```python
with DAG(
    dag_id="entsoe_landing",
    deadline=DeadlineAlert(
        reference=DeadlineReference.DAGRUN_LOGICAL_DATE,
        interval=timedelta(minutes=3),  # SLO: pipeline must finish in 3 min
        callback=AsyncCallback(
            MattermostWebhookNotifier,
            kwargs={"text": "SLO missed for {{ dag_run.dag_id }}"},
        ),
    ),
):
```

## Dynamic DAG Generation

### For 90 ENTSO-E domains

Do NOT create 90 separate DAG files. Use one file that generates them:

```python
# dags/entsoe_domains.py
from my_entsoe_domains import ACTIVE_DOMAINS  # from YAML config

for domain in ACTIVE_DOMAINS:
    @dag(
        dag_id=f"entsoe_{domain.name}",
        schedule="@hourly",
        start_date=datetime(2026, 1, 1),
    )
    def make_dag():
        @task
        def ingest():
            run_ingestion(domain.name)

        @task
        def stage():
            run_staging(domain.name)

        ingest() >> stage()

    make_dag()  # ← registers the DAG
```

### Performance optimization

Use `get_parsing_context()` to skip generating 89 unused DAGs when executing one task:

```python
from airflow.sdk import get_parsing_context

current_dag_id = get_parsing_context().dag_id

for domain in ACTIVE_DOMAINS:
    if current_dag_id is not None and current_dag_id != f"entsoe_{domain.name}":
        continue  # skip — only generate the DAG being executed
    # ... generate DAG
```

### Best practices

- ✅ Store domain list in YAML/JSON file in dags folder
- ✅ Use env vars for environment-specific config
- ❌ Do NOT use Airflow Variables in top-level code (creates DB connection on every parse)
- ✅ Use stable sorting for consistent task ordering in UI

## Lessons Learned from Failed Setup (2026-07-30)

### What went wrong

1. **Only 3 services** (postgres, scheduler, api-server) — missing dag-processor, worker, triggerer, redis, init
2. **SequentialExecutor** — Airflow 3.x force-changes it to LocalExecutor with PostgreSQL, but without a worker, tasks have nowhere to run
3. **`WORKFLOW_API_SERVER_URL`** — old Airflow 2.x variable name. Must be `EXECUTION_API_SERVER_URL` in 3.x
4. **No JWT secret** — `AIRFLOW__API_AUTH__JWT_SECRET` missing, inter-service auth broken
5. **SimpleAuthManager** — random password on every clean DB, no fixed password support
6. **No `airflow-init`** — DB migrations done manually via `airflow db migrate`
7. **No `airflow-dag-processor`** — DAGs parsed by nobody, stuck in `queued`
8. **No Redis** — required for CeleryExecutor, which is the only executor the official compose uses

### Root cause

We built Airflow 3.3.0 with the architecture understanding of Airflow 2.x.
Airflow 3.x is a fundamentally different architecture — more services, CeleryExecutor by default, separate DAG processor.

### How to fix

Use the official 8-service docker-compose as base. Adapt volumes and env vars for our project.
Use FAB auth with fixed password from `.env`.

## DO NOT (Airflow anti-patterns)

- ❌ Don't use `SimpleAuthManager` — random passwords, no persistence
- ❌ Don't use `WORKFLOW_API_SERVER_URL` — wrong name for 3.x
- ❌ Don't use `SequentialExecutor` with PostgreSQL — gets force-changed to LocalExecutor
- ❌ Don't run `airflow db migrate` manually — use `airflow-init` service
- ❌ Don't use Airflow Variables in DAG top-level code — DB connection on every parse
- ❌ Don't skip `dag-processor` service — DAGs won't be parsed
- ❌ Don't skip `triggerer` — deferrable operators won't work
- ❌ Don't hardcode IPs in compose — use Docker service names (postgres, redis, airflow-api-server)

## Quick Reference: Fix our compose

The minimal changes to fix our setup:

1. Add services: `redis`, `airflow-dag-processor`, `airflow-worker`, `airflow-triggerer`, `airflow-init`
2. Change `AIRFLOW__CORE__EXECUTOR` → `CeleryExecutor`
3. Add `AIRFLOW__CELERY__BROKER_URL` → `redis://:@redis:6379/0`
4. Change `WORKFLOW_API_SERVER_URL` → `EXECUTION_API_SERVER_URL`
5. Add `AIRFLOW__API_AUTH__JWT_SECRET` and `AIRFLOW__API_AUTH__JWT_ISSUER`
6. Switch to `FabAuthManager` (requires `apache-airflow-providers-fab`)
7. Create `.env` file with `AIRFLOW_USERNAME`, `AIRFLOW_PASSWORD`, JWT secret
8. Make `airflow-init` handle DB migration + user creation
9. Replace `command: airflow scheduler` with multi-command containers (api-server, scheduler, dag-processor, worker, triggerer)

## Debugging DAG Parse Failures (2026-08-01)

### When a DAG doesn't appear in UI

**Step 1 — Check import errors:**
```bash
docker exec airflow-airflow-api-server-1 airflow dags list-import-errors
```
Returns `No data found` if all DAG files parse cleanly.

**Step 2 — Check dag-processor logs:**
```bash
docker logs airflow-airflow-dag-processor-1 --tail 50
```
Look for the DAG file in the processing stats table.  If it's missing,
the file can't be parsed at all.

**Step 3 — Check scheduler logs for task scheduling:**
```bash
docker logs airflow-airflow-scheduler-1 --tail 200 | grep "refresh_fms_metadata"
```

**Step 4 — Check file permissions:**
```bash
ls -la dags/refresh_fms_metadata.py
```
Airflow container runs as `uid=50000`.  The DAG file MUST have `chmod 644`
(world-readable).  `chmod 600` → PermissionError → DAG silently skipped.

### Common causes of invisible DAGs

| Cause | Symptom | Fix |
|---|---|---|
| Wrong permission (600) | File not in dag-processor stats | `chmod 644 dags/*.py` |
| Python syntax error | DAG not in list, no import error shown | `python3 -c "exec(open('dags/x.py').read())"` |
| Wrong Airflow import | `ImportError` in scheduler logs | Use `from airflow.sdk import DAG` (Airflow 3.x) |
| DAG paused by default | DAG in list but not running | `airflow dags unpause <dag_id>` |

## DAG Writing: Airflow 3.x Patterns (2026-08-01)

### Correct imports

```python
# Airflow 3.x — official import
from airflow.sdk import DAG

# Operators
from airflow.providers.standard.operators.bash import BashOperator

# List-to-list dependencies
from airflow.sdk import cross_downstream
```

### Jinja templates in BashOperator

```python
# These work inside bash_command:
"{{ dag_run.run_id }}"          # unique per DAG execution
"{{ dag.dag_id }}"              # DAG name
"{{ task.task_id }}"            # current task ID
"{{ execution_date }}"          # logical date
"{{ ts }}"                       # timestamp
```

⚠️ `{{ run_id }}` (without `dag_run.`) does NOT work in Airflow 3.x.
Use `{{ dag_run.run_id }}`.

### List-to-list dependencies

```python
# WRONG — not supported by Airflow
crawl_tasks >> finalize

# RIGHT — manual loop
for c in crawl_tasks:
    c >> finalize

# ALSO RIGHT — cross_downstream (pairs list1[i] → list2[i])
from airflow.sdk import cross_downstream
cross_downstream(analyze_tasks, crawl_tasks)
```

### New DAGs are paused by default

```bash
airflow dags unpause refresh_fms_metadata
```

## Logging Architecture (2026-08-01)

### Airflow's built-in task log structure

Airflow automatically writes task logs to:
```
{AIRFLOW_HOME}/logs/
  dag_id={dag_id}/
    run_id={run_id}/
      task_id={task_id}/
        attempt={try_number}.log
```

This is handled by `FileTaskHandler` — no configuration needed.

### Airflow env vars for task context

Every task has these env vars set automatically:

| Env var | Example value |
|---|---|
| `AIRFLOW_CTX_DAG_ID` | `refresh_fms_metadata` |
| `AIRFLOW_CTX_DAG_RUN_ID` | `manual__2026-08-01T12:03:48.375882+00:00` |
| `AIRFLOW_CTX_TASK_ID` | `analyze_delta_iop` |
| `AIRFLOW_CTX_TRY_NUMBER` | `1` |

Use these in Python code for structured logging — **no Jinja templates needed in DAG files**.

### Where to find task logs

- **Task is running / completed:** `/opt/airflow/logs/` on the **worker** container, NOT the api-server
- **Task is queued / scheduled:** no log file yet — wait for worker to pick it up
- **UI shows logs:** webserver reads from worker via HTTP (port 8793)

### BashOperator stdout → Airflow UI

BashOperator captures subprocess stdout automatically.  No extra logging
configuration needed — anything printed to stdout appears in the task log
in Airflow UI.

### Python logging during task execution

During task execution, Airflow configures the **root logger** to write to
the task log.  If you set `logger.propagate = False` on your package
logger, your logs will NOT appear in Airflow's task log (they go only to
your custom handlers).  This is intentional for separation: stdout = Airflow
UI, JSONL files = Loki/Grafana.

### Our logging setup

```
stdout → Airflow captures → visible in UI
JSONL file → .data/logs/dag_id={dag}/run_id={run}/task_id={task}.jsonl → Promtail → Loki → Grafana
```

Env vars `AIRFLOW_CTX_*` are read automatically by `setup_logging()` —
no DAG changes, no Jinja templates, no `--log-run-id` CLI args.

## Docker Volume Permissions (2026-08-01)

### The problem

Airflow container runs as `uid=50000`.  Files it creates on mounted
volumes are owned by `50000:root`.  Host user (`donald_trump`, uid=1000)
cannot delete them without `sudo`.

### The fix

```bash
# One-time: make the logs directory world-writable
sudo chmod -R 777 .data/logs
sudo chmod g+s .data/logs    # setgid — new files inherit group
```

Alternative (more secure): run Airflow container with matching UID:
```yaml
# docker-compose.yml
environment:
  AIRFLOW_UID: 1000
```

## Quick Reference: Debug Task Failures

```bash
# 1. Import errors
docker exec airflow-airflow-api-server-1 airflow dags list-import-errors

# 2. DAG processor stats (is the DAG being parsed?)
docker logs airflow-airflow-dag-processor-1 --tail 50

# 3. Read the ACTUAL task log (on the worker!)
docker exec airflow-airflow-worker-1 cat /opt/airflow/logs/dag_id=refresh_fms_metadata/run_id=manual__2026-08-01T12:17:07.856935+00:00/task_id=prepare/attempt=1.log

# 4. Scheduler activity
docker logs airflow-airflow-scheduler-1 --tail 200 | grep dag_id

# 5. Restart dag-processor to force re-parse
docker restart airflow-airflow-dag-processor-1

# 6. Unpause a DAG
docker exec airflow-airflow-api-server-1 airflow dags unpause refresh_fms_metadata
```
