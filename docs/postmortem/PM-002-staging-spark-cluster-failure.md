# PM-002: Staging DAG — Spark Cluster Failure After Reboot

## Metadata

**Severity:** Critical
**Status:** Resolved
**Date of Incident:** 2026-08-01
**Date Resolved:** 2026-08-01
**Affected Components:** Airflow DAG `staging`, Spark Connect server (ASUS), Spark workers (HP, Dell), Spark cluster networking, PySpark session builder
**Detected By:** Airflow task logs — `ObjectTransfer` ClassNotFoundException, executor connection timeouts, OOM-killed tasks
**Authors:** @stan_buren, Werner Stauffacher (OpenClaw)

## Summary

After the July 31 network migration and August 1 host reboot, the `staging` DAG — which reads CSV files from the SeaweedFS S3 landing zone and merges them into Apache Iceberg staging tables via Spark — failed silently on every execution. Tasks hung for 60+ seconds at "Reading CSV path(s)" then were killed by Airflow (exit 143). The root cause was NOT a single bug, but three independent failures across the Spark stack: (1) AWS SDK JAR version conflicts in the classpath, (2) the VPN interface capturing the Spark driver's bind address, and (3) default executor memory capped at 1 GB per worker. All three had to be fixed simultaneously; fixing any single layer left the pipeline broken.

## Timeline

| Time (UTC+3) | Event |
|---|---|
| ~13:30 | Staging DAG first run after reboot — hangs at "Reading 3 CSV path(s)" |
| ~13:33 | Airflow kills task after 60 seconds (exit 143) |
| ~13:32–15:03 | Multiple attempts — same `ObjectTransfer` error. JARs manually copied, packages reordered, Ivy cache cleared — no effect |
| ~15:09 | Read official Spark + Iceberg + SeaweedFS documentation. Identified correct package combination (matching versions, no hadoop-aws in --packages) |
| ~15:15 | Deployed correct packages. Error persists — JAR fix alone insufficient |
| ~16:19 | Stan inspects Dell executor stderr — discovers `10.0.85.1:42227` connection timeout. VPN IP is capturing the Spark driver address |
| ~16:35 | Added `SPARK_LOCAL_IP` + `spark.driver.host` + `spark.driver.bindAddress` to all three machines. Spark master/connect/workers restarted |
| ~16:37 | Added `s3-transfer-manager` JAR manually to ASUS spark/jars for the missing `ObjectTransfer` class |
| ~16:39 | Configured executor memory: `spark.executor.memory=2g`, `spark.executor.cores=2`, worker limits via host_vars (HP: 6c/7g, Dell: 4c/5g) |
| ~18:37 | **Pipeline succeeded.** 3 CSV files (38 MB) → Iceberg MERGE in 87 seconds. Metrics: processed=3, errors=0 |

## Detection

- **Primary signal:** Airflow task logs — `SparkConnectGrpcException: ObjectTransfer` after every run
- **Secondary signal:** Dell worker stderr — `Connecting to /10.0.85.1:42227 timed out (120000 ms)` — VPN IP unreachable from worker
- **Tertiary signal:** Spark Master UI — 22 finished executors (KILLED/EXITED) accumulated across today's failed runs
- **Alerting:** No alerting was configured for Spark executor failures or DAG task timeouts. **This is a monitoring gap.**

## Root Cause

### Root Cause A: AWS SDK JAR version conflict

The `spark-connect.service` was deployed with three packages pulling incompatible versions of the AWS SDK:

```
hadoop-aws:3.4.2           → AWS SDK V2, SHADED (classes relocated)
iceberg-aws-bundle:1.11.0  → AWS SDK V2, unshaded (different version)
s3-transfer-manager:2.29.52 → AWS SDK V2, unshaded (third version)
```

`hadoop-aws:3.4.2` (Hadoop 3.4 upgraded S3A to AWS SDK V2) uses a shaded bundle where all `software.amazon.awssdk.*` classes are relocated. `iceberg-aws-bundle:1.11.0` bundles an unshaded AWS SDK that predates the S3 Transfer Manager module. The `s3-transfer-manager:2.29.52` JAR provides the `ObjectTransfer` class but its base AWS SDK classes conflict with the older bundled version. Result: `ClassNotFoundException: software.amazon.awssdk.transfer.s3.model.ObjectTransfer` — the class was either absent (from the old bundle) or its dependencies were incompatible (shaded vs unshaded).

**Fix:** Removed `hadoop-aws` and `s3-transfer-manager` from `--packages`. Kept only `iceberg-spark-runtime:1.11.0` + `iceberg-aws-bundle:1.11.0` (matching versions, per official Iceberg + SeaweedFS docs). Copied `hadoop-aws-3.4.2.jar` and `s3-transfer-manager-2.29.52.jar` manually to `/opt/spark/jars/` on all machines — placed directly on the classpath without Maven transitive dependency resolution.

### Root Cause B: VPN binding the Spark driver address

ASUS hostname (`asus-25-498`) resolves to loopback (`127.0.1.1`). Spark falls back to a non-loopback interface and picks `10.0.85.1` — the `outline-tun0` VPN interface. The Spark driver binds to `10.0.85.1:42227`. Workers on HP (192.168.0.93) and Dell (192.168.0.210) are on the local network and cannot reach `10.0.85.1`. Result: executor connection timeout after 120 seconds, executors killed, tasks never execute. 22 executors were created and killed across today's failed runs.

**Fix:** Added `SPARK_LOCAL_IP` environment variable to all Spark systemd service files (master, connect, workers). Added `spark.driver.host` and `spark.driver.bindAddress` to the Spark Connect server configuration. All bound to `192.168.0.x` (local network), bypassing the VPN interface entirely.

### Root Cause C: Default executor memory capped at 1 GB

Spark's default `spark.executor.memory=1g` created one executor per worker with all available cores but only 1 GB memory. The cluster had 14 GB RAM available (HP: 10 GB, Dell: 4 GB) but only 2 GB was used. This didn't block execution but slowed it significantly and risked OOM on larger datasets.

**Fix:** Set `spark.executor.memory=2g` and `spark.executor.cores=2`. Limited worker capacity via `spark.worker.cores` and `spark.worker.memory` per host (HP: 6c/7g → 3 executors, Dell: 4c/5g → 2 executors). Total: 10 GB across 5 executors.

### Why was it not caught earlier?

- The VPN network migration (July 31) moved the VPN from ASUS to HP, but ASUS's VPN interface (`outline-tun0`) remained active and Spark was not configured to ignore it
- JAR version conflicts were silent — `--packages` resolved and downloaded all artifacts successfully; the classloader failure only manifested at runtime when Spark Connect's `analyzePlan` tried to instantiate S3 Transfer Manager classes
- No integration test existed for the staging DAG after infrastructure changes
- Spark executor memory was never explicitly configured — the default 1 GB worked for tiny test datasets and was never challenged with production data

## Impact

| Metric | Value |
|---|---|
| **Duration** | ~5 hours of failed staging DAG execution |
| **Data loss** | None — pipeline is idempotent; CSV files remained in landing zone; ingestion attempt logs preserved in PostgreSQL |
| **Failed DAG runs** | ~20 runs of `staging` (mix of scheduled and manual triggers) |
| **Executors killed** | 22 executors across multiple Spark Connect application instances |
| **Root causes** | 3 independent failures (JARs, network, memory) |
| **User-facing impact** | None — internal pipeline; landing DAG continued to download CSVs successfully |

## Resolution

### Immediate actions

- Manually copied `hadoop-aws` and `s3-transfer-manager` JARs to `/opt/spark/jars/` on ASUS
- Added `SPARK_LOCAL_IP` to all systemd service files
- Configured executor memory and worker limits

### Permanent fix

**Files changed:**

| File | Change |
|---|---|
| `infra/ansible/group_vars/all.yml` | Reduced packages to 2 (matching versions 1.11.0); added worker defaults |
| `infra/ansible/host_vars/hp.yml` | Worker limits: 6 cores / 7 GB |
| `infra/ansible/host_vars/dell.yml` | Worker limits: 4 cores / 5 GB |
| `infra/ansible/templates/spark-defaults.conf.j2` | Added `spark.worker.*`, `spark.executor.*`, `SPARK_LOCAL_IP` |
| `infra/ansible/templates/spark-connect.service.j2` | Added `SPARK_LOCAL_IP`, `spark.driver.host`, `spark.driver.bindAddress` |
| `infra/ansible/inventory.local.yml` | Added `ansible_connection: local` for HP |

**Deploy command:** `just cluster-deploy` — deploys spark-defaults.conf to all machines, spark-connect.service to ASUS, idempotent.

## Prevention

### Monitoring improvements

- [ ] Add Spark executor failure alert to Grafana `Cluster Nodes` dashboard
- [ ] Add DAG task timeout alert (> 60 seconds in "Reading CSV" phase → notification)
- [ ] Monitor `SPARK_LOCAL_IP` binding — alert if driver binds to non-192.168.x.x address

### Code / process improvements

- [ ] Add pre-push integration test: run staging DAG with a single test CSV, assert Spark DataFrame loads in < 30 seconds
- [ ] After any network reconfiguration, run `just cluster-deploy` to ensure Spark configs are consistent
- [ ] Document Spark JAR dependency policy: ONLY specify iceberg packages in `--packages`; all Hadoop/S3 JARs go in `/opt/spark/jars/` manually to avoid Maven dependency conflicts

### Documentation

- [ ] Postmortem filed: `docs/postmortem/PM-002-staging-spark-cluster-failure.md`
- [ ] Updated `.agents/rules/apache-airflow-knowledge.md` — Spark diagnostics checklist
- [ ] Updated `infra/README.md` — Spark worker diagnostics section
- [ ] Updated `.agents/rules/how-to-configure-infra-via-ansible.md` — Spark cluster diagnostics, correct package versions

## Lessons Learned

1. **A single pipeline failure can have multiple independent root causes across the stack.** The staging DAG failed because JARs, network, and memory were ALL broken simultaneously. Fixing any one layer left the others blocking. The diagnostic pattern: work from the top of the stack down (code → Spark Connect → cluster → network → OS), not sideways.

2. **VPN interfaces MUST be explicitly excluded from Spark's interface detection.** `SPARK_LOCAL_IP` is not optional when the host has tunnel interfaces. If Spark can see a VPN IP, it WILL bind to it — and workers on the local network won't be able to reach it.

3. **Maven `--packages` is dangerous when multiple artifacts pull the same dependency in different versions.** The classloader has no way to reconcile shaded Hudson AWS SDK with unshaded Iceberg AWS SDK. The only safe approach: use `--packages` ONLY for Iceberg (matching versions), and place all Hadoop/S3 JARs directly on the classpath.

4. **Spark defaults are for laptops, not clusters.** 1 GB executor memory is the default for a reason — it works on a single machine. On a 3-node cluster with 14 GB RAM, it leaves 86% of resources unused. Always configure `spark.executor.memory` and `spark.executor.cores` explicitly.

## References

- SeaweedFS Spark Iceberg Integration: https://github.com/seaweedfs/seaweedfs/wiki/Spark-Iceberg-Integration
- Iceberg Spark Getting Started: https://iceberg.apache.org/docs/latest/spark-getting-started/
- Hadoop S3A SDK V2 Upgrade: https://hadoop.apache.org/docs/current/hadoop-aws/tools/hadoop-aws/aws_sdk_upgrade.html
- Spark Master UI: http://192.168.0.131:8080
- Grafana dashboard: `grafana.stan-buren.ru` → `ENTSOE` → `Cluster Nodes`
- Ansible spark playbook: `infra/ansible/spark.yml`
- Spark session builder: `src/entsoe_pipeline/spark/spark_builder.py`
