# ADR-012: Migration from Kestra to Apache Airflow Orchestrator

## Metadata

**Status:** Accepted
**Version/Date:** v1.0 / 2026-07-30

## Title

Migration from Kestra (YAML-based) to Apache Airflow (Python-based) for Pipeline Orchestration

## Description

We will replace the Kestra orchestrator with Apache Airflow, converting all three Kestra YAML flows into Python DAGs while maintaining identical job execution logic. Airflow will run in a Docker container alongside the project codebase mounted as volumes, eliminating the Docker-in-Docker pattern required by Kestra.

## Context

The ENTSO-E pipeline currently uses **Kestra v1.3** (Java-based, YAML-defined flows) running in a Docker container. Each Kestra flow executes Python jobs inside a **separate** `entsoe-pipeline:latest` Docker image via Kestra's Docker task runner. This architecture creates several practical problems:

1. **Docker-in-Docker overhead:** Kestra (Java container) spawns Python jobs inside a second container (`entsoe-pipeline:latest`). Two Docker daemon layers, two image registries, two networking stacks.

2. **Full image rebuild on every code change:** Because job code is baked into the `entsoe-pipeline:latest` image (via `COPY`), any change to `jobs/`, `src/`, or `config/` requires a full Docker rebuild. With `uv sync` and layer caching this takes 30–60 seconds — unacceptable for rapid iteration.

3. **YAML verbosity:** The `refresh_fms_metadata` flow requires 180+ lines of YAML to express what would be a 15-line Python loop over domains and environments. Conditional logic (`{% if inputs.test %}`) is brittle Jinja2 templating embedded in YAML strings.

4. **Image size:** The Kestra image (`kestra/kestra:v1.3`) is **6.89 GB**, mostly JVM and bundled plugins. This increases pull times, disk usage, and cold-start latency.

5. **Limited ecosystem:** Kestra's plugin marketplace and community documentation are significantly smaller than Airflow's. Finding answers to operational questions (SLA configuration, alerting, metric export) requires reading Java source code.

In contrast, Apache Airflow is the de-facto industry standard for Python-based data pipeline orchestration. It has 45,000+ GitHub stars, 17,000+ forks, a massive plugin ecosystem, and native Python DAG authoring.

## Decision Drivers

- **Developer velocity:** Code changes must be reflected in <30 seconds without image rebuilds.
- **Image size:** The orchestrator image should consolidate both the scheduler AND job execution into a single image, eliminating the separate `entsoe-pipeline` image required by Kestra.
- **Authoring ergonomics:** DAGs must be Python code with IDE autocompletion, type checking, and standard control flow (loops, functions).
- **Industry standard:** Using Airflow signals competence to potential employers (TradingView, European contractors).
- **Observability:** Native integration with our existing Grafana + Loki stack.

## Alternatives

- **Option A (Keep Kestra):** Continue with Kestra, accepting the Docker rebuild penalty and 6.89 GB image.  
  *Pros:* Zero migration effort. *Cons:* All problems listed above remain. Image rebuild cycle slows iteration.

- **Option B (Celery + Redis):** Use Celery as a Python-native task queue with Redis broker.  
  *Pros:* Lighter than Airflow, pure Python. *Cons:* No built-in DAG scheduling UI, no SLA tracking, no retry history dashboard. Would need to build a frontend from scratch.

- **Option C (Apache Airflow in Docker):** Replace Kestra with Airflow, running in a Docker container with project code mounted as volumes.  
  *Pros:* Industry standard, Python DAGs, no Docker-in-Docker, <30s code refresh, single image replaces Kestra + entsoe-pipeline. *Cons:* One-time migration of 3 Kestra flows to Python DAGs (~2 hours).

### Decision Framework

| Criterion (Weight) | Kestra | Celery+Redis | Airflow |
|---|---|---|---|
| Developer Velocity (30%) | 2 | 4 | **5** |
| Industry Standard (25%) | 2 | 2 | **5** |
| Image Consolidation (15%) | 1 | 5 | **4** |
| Observability (15%) | 3 | 2 | **5** |
| Migration Effort (15%) | 5 | 3 | **4** |
| **Total** | **2.55** | **3.20** | **4.75 ✅** |

## Decision

We will adopt **Apache Airflow** running in a Docker container with the `apache/airflow:latest` base image. The project source code (`dags/`, `jobs/`, `src/`, `config/`, `config_env/`) will be mounted as Docker volumes, not baked into the image. Only Python dependencies (`pyproject.toml` → `uv sync --frozen --no-dev --no-install-project`) are installed at build time.

The three existing Kestra flows will be converted to Python DAGs:
- `dags/landing.yml` → `dags/landing.py`
- `dags/refresh_fms_metadata.yml` → `dags/refresh_fms_metadata.py`
- `dags/staging.yml` → `dags/staging.py`

Kestra containers (`kestra`, `kestra_postgres`) are marked with the ``kestra`` Compose profile in `docker/docker-compose.yml` and will not start by default. They will be fully removed after the Airflow deployment is validated.

## High-Level Architecture

```mermaid
graph TD
    A[Apache Airflow Scheduler] --> B[Airflow Webserver :8084]
    A --> C[Airflow Postgres]
    A --> D[DAGs directory /opt/airflow/dags]
    D --> E[PythonOperator: jobs/landing/ingest_my_entsoe_domains.py]
    D --> F[PythonOperator: jobs/staging/ingest_landing_csv_to_lakehouse.py]
    D --> G[PythonOperator: jobs/refresh_fms_metadata.py]
    
    subgraph "Docker Volume Mounts (host)"
        H[dags/]
        I[jobs/]
        J[src/]
        K[config/]
        L[config_env/]
        M[.data/logs/]
    end
    
    H -.-> D
    I -.-> E
    J -.-> E
    K -.-> E
    L -.-> E
    M -.-> N[Promtail → Loki → Grafana]
```

## Related Requirements

### Functional Requirements

- **FR-1:** The system must execute all three existing pipeline jobs (landing preparation, domain ingestion, staging to Iceberg) with identical behavior as Kestra.
- **FR-2:** The Airflow webserver UI must be accessible for DAG monitoring and manual triggering.

### Non-Functional Requirements

- **NFR-1 (Image consolidation):** A single Airflow image must replace both the Kestra orchestrator (6.89 GB) AND the separate `entsoe-pipeline` job-execution image.
- **NFR-2 (Code refresh):** Changes to DAGs, jobs, or source code must be reflected without image rebuild.
- **NFR-3 (Path consistency):** All host paths in Docker volumes must use the SSOT path system (`paths.yml` → `paths.py` → `justfile` export → Compose `${VAR}`).

### Integration Requirements

- **IR-1:** The `RunsLogger` must detect Airflow's `AIRFLOW_CTX_DAG_RUN_ID` environment variable (falling back to `KESTRA_EXECUTION_ID` for transition period).
- **IR-2:** Pipeline logs must continue flowing through `setup_logging(use_json=True)` → `.data/logs/` → Promtail → Loki → Grafana.

### Performance Requirements

- **PR-1:** Airflow DAG parsing interval must be ≤30 seconds to ensure code changes are reflected promptly during development.
- **PR-2:** The Airflow scheduler must handle all three DAGs concurrently without task queue backpressure under normal operating conditions.

## Related Decisions

- **ADR-001** (Centralized YAML Configuration): Airflow port and path configurations are stored in `config_env/ports.yml` and `config/paths.yml`.
- **ADR-005** (Pull-Request-Driven Git Workflow): DAG changes follow the same feature-branch workflow as all other code.

## Design

### Architecture Overview

The Airflow deployment uses a single custom `Dockerfile` based on `apache/airflow:latest`:

```dockerfile
FROM apache/airflow:latest
COPY --from=ghcr.io/astral-sh/uv:latest /uv /bin/uv
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
ENV PYTHONPATH=/opt/airflow/src:/opt/airflow:$PYTHONPATH
```

Three services in `docker/airflow/docker-compose.yml`: `airflow-postgres` (metadata DB), `airflow-scheduler` (DAG execution), `airflow-webserver` (UI on port 8084).

All project directories are mounted as volumes using SSOT-exported environment variables (`${DAGS_DIR}`, `${JOBS_DIR}`, `${SRC_DIR}`, etc.). No hardcoded paths.

### Implementation Details

**In `dags/landing.py`:**

```python
from airflow import DAG
from airflow.operators.python import PythonOperator

def _prepare_ingestion() -> None:
    from jobs.landing.prepare_landing_ingestion import main
    main()

def _ingest_domains() -> None:
    from jobs.landing.ingest_my_entsoe_domains import main
    main()

with DAG(dag_id="landing", schedule="@daily", ...):
    prepare_ingestion = PythonOperator(task_id="prepare_ingestion", python_callable=_prepare_ingestion)
    ingest_domains = PythonOperator(task_id="ingest_domains", python_callable=_ingest_domains)
    prepare_ingestion >> ingest_domains
```

The `refresh_fms_metadata` DAG uses a Python loop over `DOMAINS × ENVIRONMENTS` (18 tasks) instead of Kestra's 200+ lines of YAML. Tasks are flat (not nested in TaskGroups) for maximum scheduler parallelism.

**In `src/entsoe_pipeline/logger/core/runs_tracker.py`:**

```python
self.run_id = (
    os.environ.get("AIRFLOW_CTX_DAG_RUN_ID")
    or os.environ.get("KESTRA_EXECUTION_ID")  # backward compat during transition
    or str(uuid.uuid4())
)
```

### Configuration

**In `config_env/ports.yml`:**

```yaml
airflow_webserver: 8084
```

**In `config/paths.yml`:**

```yaml
DAGS_DIR: "dags"
JOBS_DIR: "jobs"
```

**In `justfile`:**

```makefile
airflow_webserver_port := `uv run python -c "from entsoe_pipeline import get_ports_config; print(get_ports_config().airflow_webserver)"`
export AIRFLOW_WEBSERVER_PORT := airflow_webserver_port

airflow-up:
    docker compose --env-file .env -f docker/airflow/docker-compose.yml up -d --build
```

## Testing

**Integration test for Airflow DAG integrity:**

```python
import pytest
from airflow.models import DagBag


def test_all_dags_load_without_errors() -> None:
    """Verify every DAG in dags/ parses without import or syntax errors."""
    dag_bag = DagBag(dag_folder="dags/", include_examples=False)
    assert len(dag_bag.import_errors) == 0, (
        f"DAG import errors: {dag_bag.import_errors}"
    )
    assert dag_bag.dags, "No DAGs were loaded"


@pytest.mark.parametrize("dag_id", ["landing", "staging", "refresh_fms_metadata"])
def test_dag_task_count(dag_id: str) -> None:
    """Verify each DAG has the expected number of tasks."""
    dag_bag = DagBag(dag_folder="dags/", include_examples=False)
    dag = dag_bag.get_dag(dag_id)
    assert dag is not None, f"DAG '{dag_id}' not found"
    task_count = len(dag.tasks)
    expected = {"landing": 2, "staging": 1, "refresh_fms_metadata": 20}
    assert task_count == expected[dag_id], (
        f"DAG '{dag_id}' has {task_count} tasks, expected {expected[dag_id]}"
    )
```

## Consequences

### Positive Outcomes

- **Eliminates Docker rebuild cycle:** Code changes appear in Airflow within 30 seconds (DAG parsing interval). No image rebuild needed.
- **Consolidates orchestrator and executor:** A single 7.79 GB Airflow image (base `apache/airflow:3.3.0` + 2.55 GB Python deps from `uv sync`) replaces the Kestra orchestrator (6.89 GB) AND the separate `entsoe-pipeline` build image. The `uv sync` layer is cached and only rebuilds when `uv.lock` changes.
- **Actual image size:** 7.79 GB. The `uv sync` layer (2.55 GB) is dominated by PySpark Connect JAR dependencies. However, this single image eliminates the Docker-in-Docker pattern completely — no second container, no second image build cycle.
- **Python-native DAG authoring:** IDE autocompletion, mypy type checking, standard control flow, git-diff friendly.
- **Industry-standard skill:** Airflow experience is listed on the TradingView job description and is a core competency for data engineering roles.
- **Seamless Grafana integration:** Airflow metrics can be exported to Prometheus and visualized alongside pipeline logs in our existing Grafana instance.

### Negative Consequences / Trade-offs

- **One-time migration effort:** Three Kestra YAML flows must be converted to Python DAGs (~2 hours of work).
- **Learning curve:** Airflow concepts (DAGs, Operators, XComs, Connections) differ from Kestra's task-runner model.
- **Additional Postgres instance:** Airflow requires its own metadata database (separate from `entsoe_postgres`). This adds one lightweight Postgres container (~50 MB RAM).

### Ongoing Maintenance & Considerations

- Monitor Airflow scheduler health via `airflow jobs check` in a healthcheck script.
- Rotate Airflow Postgres password periodically.
- Airflow DAG parsing interval (default 30s) should remain as-is for development; reduce to 5s in production if faster DAG refresh is needed.
- Old Kestra volumes (`docker_kestra_data`, `docker_kestra_postgres_data`) can be removed after successful Airflow validation.
- Kestra image (6.89 GB) should be removed to free disk space.

### Dependencies

- **Infrastructure:** Docker, Docker Compose.
- **Orchestration:** `apache/airflow >= 2.10`.
- **Python:** `apache-airflow` package (installed in container, not in project `pyproject.toml`).
- **Removed:** `kestra/kestra:v1.3` image, `kestra_postgres` container, `docker/kestra.yml`.

## References

- [Apache Airflow Documentation](https://airflow.apache.org/docs/) — Core concepts, DAG authoring, operators.
- [Airflow Docker Image](https://airflow.apache.org/docs/docker-stack/) — Official Docker/Podman images.
- [GitHub MCP Server](https://github.com/github/github-mcp-server) — Used for AI-assisted PR creation for DAG changes.
- [Kestra Documentation](https://kestra.io/docs) — Reference for the system being migrated away from.
- [ADR-001: Centralized YAML Configuration](ADR-001-centralized-yaml-configuration.md) — SSOT config pattern used for Airflow ports.
- [ADR-005: Pull-Request-Driven Git Workflow](ADR-005-pull-request-driven-git-commit-workflow.md) — DAG changes follow this workflow.

## Changelog

- **v1.0 (2026-07-30):** Initial accepted version. Migration completed: 3 DAGs converted, Kestra deprecated.
