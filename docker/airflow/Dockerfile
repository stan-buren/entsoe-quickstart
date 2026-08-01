FROM apache/airflow:latest
USER root
COPY --from=ghcr.io/astral-sh/uv:latest /uv /bin/uv
USER airflow

# Only dependency manifests — project code comes from volumes
COPY --chown=airflow:root pyproject.toml uv.lock README.md ./

# Install production dependencies only, not the project itself
# (src/ is mounted as a volume at runtime)
RUN uv sync --frozen --no-dev --no-install-project

# Airflow itself needs psycopg for PostgreSQL backend (outside uv venv)
# FAB auth manager is a separate provider package in Airflow 3.x
RUN pip install --no-cache-dir psycopg[binary]>=3.3.4 apache-airflow-providers-fab

# PYTHONPATH includes mounted project code
ENV PYTHONPATH=/opt/airflow/src:/opt/airflow:$PYTHONPATH
