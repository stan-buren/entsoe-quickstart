# How to Configure Infrastructure via Ansible

> Last updated: 2026-07-31

## The Pattern

Our infrastructure follows a strict SSOT pipeline:

```
config_env/*.yml ──┐
                   ├──► Python PipelineConfig ──► export_config.py ──► Ansible vars
.env (secrets only)┘
```

Ansible **never** stores its own copy of configs. At runtime, it calls Python SSOT via `lookup('pipe', ...)`.

## Directory Structure

```
infra/
├── README.md
├── network/topology.md            # network diagram + port map
└── ansible/
    ├── ansible.cfg                # host_key_checking=False, retry off
    ├── inventory.yml              # public template (safe to commit)
    ├── inventory.local.yml        # REAL ips — gitignored
    ├── group_vars/all.yml         # public constants (Spark packages)
    ├── host_vars/
    │   ├── asus.yml               # Spark worker config (cores, memory)
    │   ├── hp.yml                 # Spark worker config
    │   └── dell.yml               # Spark worker config
    ├── spark.yml                  # Spark cluster playbook
    ├── node-exporter.yml          # Prometheus node exporter
    ├── scripts/
    │   ├── export_config.py       # Python SSOT → JSON for Ansible
    │   └── export_prometheus_targets.py
    └── templates/
        ├── spark-connect.service.j2
        ├── spark-defaults.conf.j2
        └── node-exporter.service.j2
```

## Key Principles

### 1. No duplication — Python is SSOT

Config lives in `config_env/*.yml` and `.env` (secrets only!). Ansible reads these at runtime through `export_config.py`:

```yaml
# In any playbook:
vars:
  _cfg: "{{ lookup('pipe', 'cd ' + playbook_dir + '/../.. && uv run python ' +
    playbook_dir + '/scripts/export_config.py 2>/dev/null') | from_json }}"
```

### 2. .env is ONLY for secrets

Buckets, hosts, ports → `config_env/*.yml`.
API keys, passwords, tokens → `.env`.

### 3. Inventory: template vs local

- `inventory.yml` — committed, example IPs
- `inventory.local.yml` — gitignored, real IPs, used for actual deploys

```bash
ansible-playbook -i infra/ansible/inventory.local.yml infra/ansible/spark.yml
```

### 4. Docker images via local registry

ASUS runs a Docker registry at `asus:5000` (or `localhost:5000` on ASUS itself).
Pattern: build on HP → tag → push to registry → compose on target uses `image: asus:5000/...`.

```makefile
# justfile recipe pattern:
airflow-deploy:
    docker build -t asus:5000/entsoe-airflow:latest -f docker/airflow/Dockerfile .
    docker push asus:5000/entsoe-airflow:latest
    ssh asus "cd /opt/entsoe-pipeline && docker compose -f docker/airflow/docker-compose.yml up -d"
```

### 5. Ansible playbook pattern

- Use `hosts:` from inventory groups (`compute`, `storage`, `workstation`)
- Use `tags:` for different actions (`deploy`, `start`, `stop`, `restart`)
- Use `become: yes` for systemd operations
- Use `lookup('pipe', ...)` for Python SSOT, not hardcoded values
- Use `.j2` templates for config files

### 6. Paths — always through justfile exports

Never hardcode paths in playbooks or Dockerfiles. Pattern:

```
config/paths.yml → paths.py → justfile backtick → env var → Ansible/Compose
```

```makefile
# justfile
pipeline_logs_dir := `uv run python -c "from entsoe_pipeline.config import paths; print(paths.LOGS_DIR)"`
export PIPELINE_LOGS_DIR := pipeline_logs_dir
```

## Adding a New Service (example: Airflow)

### Step 1: Add config to `config_env/` (if needed)

```yaml
# config_env/hosts.yml — already has hp, asus, dell
```

### Step 2: Add paths to `config/paths.yml` (if needed)

```yaml
AIRFLOW_COMPOSE_DIR: "docker/airflow"
```

### Step 3: Write playbook `infra/ansible/airflow.yml`

```yaml
- name: Build and deploy Airflow
  hosts: workstation  # HP builds
  tags: [deploy]
  tasks:
    - name: Build Airflow image
      command: docker build -t asus:5000/entsoe-airflow:latest -f docker/airflow/Dockerfile .
      args:
        chdir: "{{ playbook_dir }}/../.."

    - name: Push to ASUS registry
      command: docker push asus:5000/entsoe-airflow:latest

- name: Start Airflow on ASUS
  hosts: compute  # ASUS runs
  tags: [deploy, start]
  tasks:
    - name: Pull image
      command: docker pull localhost:5000/entsoe-airflow:latest

    - name: Start Airflow
      command: docker compose -f /opt/entsoe-pipeline/docker/airflow/docker-compose.yml up -d
      args:
        chdir: /opt/entsoe-pipeline
```

### Step 4: Add justfile recipe

```makefile
airflow-deploy:
    ansible-playbook -i infra/ansible/inventory.local.yml infra/ansible/airflow.yml

airflow-stop:
    ssh asus "cd /opt/entsoe-pipeline && docker compose -f docker/airflow/docker-compose.yml down"
```

### Step 5: Run

```bash
just airflow-deploy
```

## Existing Infrastructure

| What | Where | Managed by |
|------|-------|-----------|
| Spark cluster | HP + ASUS + Dell | `spark.yml` |
| Node Exporter | HP + ASUS + Dell | `node-exporter.yml` |
| VPN | ASUS (Docker) | separate project |
| Registry | ASUS:5000 | Docker, manual start |
| AdGuard DNS | ASUS | Docker, manual |
| SeaweedFS S3 | HP:8333 | manual |
| PostgreSQL | HP:5432 | manual |
| Observability (Loki, Grafana, Prometheus) | HP:3001/3100/9090 | `docker/observability/docker-compose.yml` |

## Network

| Machine | IP | Role |
|---------|-----|------|
| HP | 192.168.0.93 | Workstation + Storage (SeaweedFS, PostgreSQL, Grafana) |
| ASUS | 192.168.0.131 | Compute (Spark Master, VPN, registry, nginx) |
| Dell | 192.168.0.210 | Storage (media services, backup) |

Registry: `asus:5000` (from HP), `localhost:5000` (from ASUS).
