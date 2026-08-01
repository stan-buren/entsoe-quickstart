# PM-001: OOM — refresh_fms_metadata DAG Memory Exhaustion

## Metadata

**Severity:** High
**Status:** Resolved
**Date of Incident:** 2026-08-01
**Date Resolved:** 2026-08-01
**Affected Components:** Airflow DAG `refresh_fms_metadata`, Airflow workers (CeleryExecutor), host HP (16 GB RAM)
**Detected By:** Grafana `Cluster Nodes` dashboard — RAM 100%, swap fully exhausted within 2 minutes of DAG start
**Authors:** @stan_buren, Werner Stauffacher (OpenClaw)

## Summary

DAG `refresh_fms_metadata` exhausted 16 GB RAM + 10 GB swap within 2 minutes of startup, sending the HP host into swap thrashing.  Two independent root causes were found, both triggered by 18 parallel Airflow tasks (2 environments × 9 domains):

1. **Root Cause A (first fix):** `all_env_file_details` — an unbounded list accumulating all file-metadata dicts across all folders in a domain. Used only for a one-line log summary.

2. **Root Cause B (second fix, discovered after A was patched but OOM persisted):** 18 parallel tasks each independently downloaded `Export_log_r3.csv` + `Export_oce_log_r3.csv` into pandas DataFrames — 18 copies of the same multi-hundred-MB CSVs in RAM. Plus each task called `fetchall()` on the full `fms_files` table.

The first fix reduced memory from path A, but path B remained untouched — the host still swap-thrashed.  The DAG was redesigned to download logs **once**, then distribute only lightweight crawl tasks.

**Final result (verified 2026-08-01 14:30 MSK):**

| Metric | Before | After |
|---|---|---|
| Peak RAM | 16 GB → 100%, swap 10 GB → 100% | 8 GB peak, settled 6.5 GB (base 4 GB + 2.5 GB) |
| Swap | 10 GB exhausted | < 1 MB |
| OOM kills | Multiple workers killed per run | Zero |
| Delta analysis (IOP) | N/A (was embedded in crawl) | 12 seconds |
| Delta analysis (PROD) | N/A | 1 min 15 sec |
| Crawl (heaviest: PROD Market) | ~10+ min with swap thrashing | 2 min 10 sec |
| Idempotency | Broken by OOM kills | Fully idempotent |

## Timeline

| Time (UTC+3) | Event |
|---|---|
| ~11:20 | DAG `refresh_fms_metadata` started |
| ~11:21 | RAM → 100%, swap begins filling |
| ~11:22 | Swap exhausted (10 GB). OOM-killer kills Airflow workers |
| ~11:23 | Cycle: OOM → kill → restart → OOM |
| ~11:25 | Stan notices degradation, notifies Werner |
| ~11:30 | **Root Cause A found:** `all_env_file_details` unbounded list |
| ~11:45 | Fix A deployed: running totals instead of a list (8 files changed) |
| ~11:50 | DAG restarted — OOM STILL HAPPENS. Fix A was insufficient |
| ~14:00 | Werner reads the full delta refresh code path |
| ~14:15 | **Root Cause B found:** 18× pandas DataFrames from identical log CSVs |
| ~14:45 | Fix B designed: extract delta analysis to a single phase, split DAG into 4 phases |
| ~15:00 | Fix B deployed. DAG restarted — RAM peaked at 8 GB, swap < 1 MB. Pipeline healthy. |
| ~15:10 | Second run (idempotency check): delta analysis in seconds, crawls skip (all fresh). Confirmed idempotent. |

## Detection

- **Primary signal:** Grafana `Cluster Nodes` dashboard — RAM usage instantly reached 100%, swap filled completely.
- **Secondary signals:** Airflow Web UI showed tasks cycling `queued` → `running` → `killed` → `up_for_retry`; `dmesg` contained OOM killer entries.
- **Alerting:** No swap alert existed. **This is a monitoring gap.**

## Root Cause

### Root Cause A: Unbounded list in full-scan path

`all_env_file_details` in `ingest_domain_metadata()` (`domain_metadata_crawler.py`) accumulated ALL file dicts from ALL folders in a domain:

```python
all_env_file_details = []  # ← grows without bound
for folder in folders:
    files = crawl_metadata_folder(...)
    all_env_file_details.extend(files)  # ← every dict stays in memory
```

Used only once — in `finalize_crawl_session()` → `compile_env_stats()` — for a log line.  18 parallel processes × ~150,000 dicts × ~500 bytes = **~1.35 GB** just for these lists.

**Fix:** replaced with 5 running-total variables (`total_files`, `total_original_bytes`, `total_compressed_bytes`, `min_month`, `max_month`).  Files changed:

| File | Change |
|---|---|
| `src/.../domain_metadata_crawler.py` | `all_env_file_details: list` → 5 running-total variables |
| `src/.../legacy_metadata_crawler.py` | Same |
| `src/.../metadata_crawlers_common.py` | `finalize_crawl_session` signature updated |
| `src/.../transformer.py` | `compile_env_stats` now receives aggregates |

### Root Cause B: 18× pandas DataFrames in delta-refresh path

After Fix A, the OOM persisted.  The second root cause was in `run_delta_metadata_refresh()` (`fms_metadata_delta.py`).  Each of the 18 parallel tasks independently:

1. Downloaded two multi-hundred-MB CSVs into pandas DataFrames:
   ```python
   df_std = client.download_single_file("", "Export_log_r3.csv")   # ~100-200 MB → pandas
   df_oce = client.download_single_file("", "Export_oce_log_r3.csv")  # ~100-200 MB → pandas
   ```

2. Called `fetchall()` on the full `fms_files` table:
   ```python
   db_file_rows = conn.execute(select(...)).fetchall()  # millions of rows
   ```

3. Built intermediate lists (`std_records`, `oce_records`, dicts for `db_files`, `folder_crawled_at`).

The two CSV files are **identical for all 18 tasks within the same environment**, yet each task downloaded and parsed them independently.  Memory breakdown:

| Per-task item | Size | × 18 |
|---|---|---|
| Two pandas DataFrames (CSV + overhead) | ~400 MB | **7.2 GB** |
| `fetchall()` — all `fms_files` rows | ~100 MB | **1.8 GB** |
| Python process + SQLAlchemy engine | ~100 MB | **1.8 GB** |
| **Total** | **~600 MB** | **~10.8 GB** |

**Fix:** redesigned the DAG from 3 phases to 4 phases, inserting a new `analyze_delta` phase that runs ONCE per environment:

```
Before:  prepare → 18× crawl(env, domain) → finalize
After:   prepare → 2× analyze_delta(env) → 18× crawl_dirty_only(env, domain) → finalize
```

New files:

| File | Purpose |
|---|---|
| `jobs/fms_metadata/analyze_fms_delta.py` | Downloads logs ONCE per env, writes dirty-folder list to `.data/dirty_folders/<env>.json` |
| `jobs/fms_metadata/crawl_dirty_folder.py` | Reads JSON, crawls only assigned dirty leafs. No pandas, no fetchall() |
| `dags/refresh_fms_metadata.py` | Updated to 4-phase DAG |
| `config/paths.yml` | Added `DIRTY_FOLDERS_DIR: ".data/dirty_folders"` |

Memory after fix:

| Phase | Memory |
|---|---|
| `analyze_delta` (2 tasks, sequential) | ~400 MB each |
| `crawl_dirty_only` (18 tasks, parallel) | ~80 MB each = **1.4 GB total** |
| **Peak** | **~2 GB** (vs ~10 GB before) |

### Why was it not caught earlier?

- Swap monitoring was missing in Grafana — no `node_memory_SwapFree_bytes` panel
- The first fix (A) looked correct and was code-reviewed; nobody re-tested with a full parallel run before declaring victory
- The delta-refresh path downloads logs *before* checking whether a full scan fallback is needed — the pandas DataFrames are always loaded even for lightweight incremental runs
- The code path that exploded (log download) was in a different file (`fms_metadata_delta.py`) from the code that was fixed (`domain_metadata_crawler.py`)

## Impact

| Metric | Value |
|---|---|
| **Duration** | ~30 minutes of degraded DAG execution (first run); persisted across multiple runs until Fix B |
| **Data loss** | None — pipeline is idempotent, data intact |
| **Memory peak** | 16 GB RAM → 100%, 10 GB swap → 100% |
| **Affected DAG runs** | 2+ runs of `refresh_fms_metadata` in swap-thrashing state |
| **Processes killed** | Multiple Airflow workers OOM-killed, automatic Airflow restart |
| **User-facing impact** | None — internal metadata pipeline |

## Resolution

### Immediate actions

During diagnostics, the DAG was not stopped — tasks were killed and restarted by Airflow, and the pipeline slowly crawled to completion through swap.

### Permanent fix

**Fix A (11:45):** `all_env_file_details` → running totals.  Reduced memory in the full-scan path but did NOT fix the delta-refresh path.

**Fix B (14:45):** DAG redesigned — delta analysis extracted to a single non-parallel phase.  The 18 parallel tasks no longer download logs or call `fetchall()`.

### Prevention

- [ ] Add swap usage panel to Grafana `Cluster Nodes` dashboard
- [ ] Add Prometheus alert: `node_memory_SwapFree_bytes < 1GB` → Mattermost `/entsoe-alerts`
- [ ] Add pre-push test: run `refresh_fms_metadata` with 2 parallel tasks and verify memory stays under 4 GB
- [ ] Code review rule: flag any `fetchall()` without LIMIT or pagination
- [ ] Code review rule: flag any large file download inside a parallel task that could be shared

## Prevention

### Monitoring improvements

- [ ] Add swap usage panel to Grafana `Cluster Nodes` dashboard
- [ ] Add Prometheus alert: `node_memory_SwapFree_bytes < 1GB` → Mattermost `/entsoe-alerts`
- [ ] Add per-worker memory metrics to Airflow monitoring

### Code / process improvements

- [ ] Add pre-push integration test: run DAG with 2 parallel domains, assert RAM < 4 GB
- [ ] Code review checklist: flag `fetchall()` without LIMIT, flag `.extend()` in unbounded loops
- [ ] Code review checklist: flag any file download inside a parallel task that could be shared across workers

### Documentation

- [ ] Postmortem filed: `docs/postmortem/PM-001-oom-refresh-fms-metadata.md`
- [ ] Document the two-root-cause pattern in `.agents/rules/` — when a fix doesn't resolve the incident, re-audit the ENTIRE execution path, not just the patched function

## Lessons Learned

1. **A single incident can have multiple independent root causes.** After fixing the obvious memory leak in the full-scan path, the OOM persisted — forcing a second, deeper audit of the delta-refresh path. Always verify the fix under production load before closing.

2. **Parallel tasks downloading identical data is a silent memory bomb.** 18 workers × the same CSV = 18 copies in RAM. The design smell: if two tasks in a DAG need the same input, that input should be a separate upstream task.

3. **Swap is the canary for memory leaks.** RAM spikes are hard to catch in real time; swap exhaustion is visible and slow. A Prometheus alert on `node_memory_SwapFree_bytes` would have caught this minutes before the OOM killer activated.

4. **fetchall() on a growing table will eventually OOM regardless of parallelism.** Even a single worker loading millions of `fms_files` rows into a Python list is unsustainable. Future-proof with server-side cursors or paginated queries.

## References

- Grafana dashboard: `grafana.stan-buren.ru` → `ENTSOE` → `Cluster Nodes`
- DAG: `dags/refresh_fms_metadata.py`
- Delta refresh: `src/entsoe_pipeline/fms_metadata/core/fms_metadata_delta.py` → `run_delta_metadata_refresh()`
- Full scan: `src/entsoe_pipeline/fms_metadata/core/domain_metadata_crawler.py` → `ingest_domain_metadata()`
- New delta analysis: `jobs/fms_metadata/analyze_fms_delta.py`
- New lightweight crawler: `jobs/fms_metadata/crawl_dirty_folder.py`
- Paths SSOT: `config/paths.yml` → `DIRTY_FOLDERS_DIR`
