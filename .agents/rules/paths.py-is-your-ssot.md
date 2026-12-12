---
trigger: always_on
---

# You have one SSOT for implementing paths

## When you decide to add a path to some python script, dockerfile, bash script, whatever.

> Your SSOT is this script: `src/entsoe_pipeline/config/paths.py`

> # IMPORTANT:
> do not write your custom paths in any other file or script.

## Where do paths actually live?

Paths are declared in `config/paths.yml` as relative paths from `PROJECT_ROOT`. The script `paths.py` loads this YAML at import time and converts every key to an absolute path constant. This means:

- **paths.yml** — the human-readable SSOT
- **paths.py** — the machine-readable SSOT (auto-generated from paths.yml)

# How to implement paths?

## Follow this steps:

### 1. Open at project root `config/paths.yml`

### 2. Add your new path constant (UPPERCASE, relative to PROJECT_ROOT)

> Example: `LOGS_DIR: "data/logs"`

### 3. The path is now available as `from entsoe_pipeline.config import paths; paths.LOGS_DIR`

> No changes to `paths.py` needed — it dynamically loads ALL keys from `paths.yml`.

### 4. Import this constant in your Python script

> Example: `from entsoe_pipeline.config.paths import LOGS_DIR`

### 5. **(OPTIONAL)** Add the constant to `tests/test_paths.py` to validate it

## Using paths in Docker Compose (NO HARDCODING!)

Docker Compose does NOT have access to Python. Use the justfile export pattern:

### Step 1: Extract the path in justfile via backtick

```makefile
pipeline_logs_dir := `uv run python -c "from entsoe_pipeline.config import paths; print(paths.LOGS_DIR)"`
```

### Step 2: Export it as an environment variable

```makefile
export PIPELINE_LOGS_DIR := pipeline_logs_dir
```

### Step 3: Reference in docker-compose.yml via `${VARIABLE}`

```yaml
volumes:
  - ${PIPELINE_LOGS_DIR}:/var/log/pipeline:ro
```

### Step 4: The justfile recipe simply calls docker compose (no inline vars needed — export handles it)

```makefile
observability-up:
    docker compose --env-file .env -f docker/observability/docker-compose.yml up -d
```

### ❌ NEVER do this:

```yaml
# WRONG — hardcoded absolute path
volumes:
  - /home/donald_trump/developer/entsoe-pipeline/data/logs:/var/log/pipeline:ro
```

```yaml
# WRONG — relative path (fragile, breaks if compose file moves)
volumes:
  - ../../data/logs:/var/log/pipeline:ro
```

```makefile
# WRONG — ugly inline env var in command
observability-up:
    PIPELINE_LOGS_DIR="{{pipeline_logs_dir}}" docker compose -f ... up -d
```

## Using paths in bash scripts (justfile recipes)

### Via justfile variable (preferred):

```makefile
some-dir := `uv run python -c "from entsoe_pipeline.config import paths; print(paths.SOME_DIR)"`

my-recipe:
    cp file.txt {{some-dir}}/
```

### Via direct uv run in bash:

```bash
DIR=$(uv run python -c "from entsoe_pipeline.config import paths; print(paths.SOME_DIR)")
cp file.txt "$DIR/"
```

## Using paths in Dockerfiles

Dockerfiles CANNOT run uv/python at build time. Use build args passed from justfile:

```makefile
my-build:
    docker build --build-arg PIPELINE_LOGS_DIR="{{pipeline_logs_dir}}" -f docker/Dockerfile .
```

```dockerfile
ARG PIPELINE_LOGS_DIR
RUN mkdir -p ${PIPELINE_LOGS_DIR}
```

## Path categories (common patterns in paths.yml)

- `*_DIR` — directories (`SRC_DIR: "src"`, `LOGS_DIR: "data/logs"`)
- `*_YML` — YAML config files (`PATHS_YML: "config/paths.yml"`)
- `*_PY` — Python scripts (`INIT_DB_SCHEMA_PY: "src/entsoe_pipeline/db/init_entsoe_metadata_db_schema.py"`)
- `*_JSON` — JSON data files (`ISEBERG_SCHEMAS_REGISTRY_JSON: ".data/iseberg_schemas_registry.json"`)

## Adding a new path — checklist

- [ ] Added to `config/paths.yml` (UPPERCASE key, relative path value)
- [ ] Added to `tests/test_paths.py` (validate the constant exists and is a Path)
- [ ] For Docker usage: added justfile backtick extraction + export
- [ ] For Compose volumes: using `${VARIABLE}` syntax, NOT hardcoded/relative path
- [ ] For Python usage: import from `entsoe_pipeline.config.paths`
