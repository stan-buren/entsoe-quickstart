# PM-[PM #]: [Concise Incident Title]

## Metadata

**Severity:** [Critical | High | Medium | Low]
**Status:** [Open | Investigating | Resolved | Closed]
**Date of Incident:** YYYY-MM-DD
**Date Resolved:** YYYY-MM-DD
**Affected Components:** [e.g., Airflow DAG `refresh_fms_metadata`, PostgreSQL]
**Detected By:** [e.g., Grafana Cluster Nodes dashboard — swap exhaustion, Prometheus alert, user report]
**Authors:** [@author1, @author2]

## Summary
<!-- 1–2 sentence TL;DR: what broke, why, and how it was fixed. -->
[Brief summary]

## Timeline

| Time (UTC+3) | Event |
|---|---|
| [HH:MM] | [What happened / what was observed] |
| [HH:MM] | [First detection] |
| [HH:MM] | [Root cause identified] |
| [HH:MM] | [Fix deployed] |
| [HH:MM] | [Incident resolved, systems stable] |

## Detection
<!-- 
How was the incident first noticed? Be specific: which dashboard, which metric,
which alert fired, or who reported it.
-->

- **Primary signal:** [e.g., Grafana `Cluster Nodes` — swap usage spiked to 100%]
- **Secondary signals:** [e.g., Airflow tasks being killed by OOM killer, `dmesg` OOM logs]
- **Alerting:** [e.g., No alert was configured for swap usage — detected manually / via routine check]

## Root Cause

<!--
Describe the underlying technical cause. Do not blame people. Explain the mechanism.
-->

[Technical explanation of what caused the incident]

### Why was it not caught earlier?

- [e.g., No swap monitoring in Grafana]
- [e.g., Code review did not flag unbounded list accumulation]
- [e.g., Incident manifested only under full production load (all 18 domains in parallel)]

## Impact

<!--
Quantify the damage. Use concrete numbers where possible.
-->

| Metric | Value |
|---|---|
| **Duration** | [e.g., ~30 min of degraded pipeline performance] |
| **Data loss** | [e.g., None — pipeline is idempotent, no data corrupted] |
| **Memory peak** | [e.g., 16 GB RAM + 10 GB swap fully exhausted] |
| **Affected DAG runs** | [e.g., 2 out of 3 `refresh_fms_metadata` runs killed by OOM] |
| **User-facing impact** | [e.g., None — internal metadata pipeline only] |

## Resolution

<!--
What was done to stop the bleeding and fix the root cause.
-->

### Immediate actions

- [e.g., Reduced DAG concurrency / paused crawl tasks]
- [e.g., Restarted Airflow worker]

### Permanent fix

**PR/Commit:** [link or hash]

**Files changed:**

| File | Change |
|---|---|
| `[path/to/file.py]` | [What was changed] |

**Technical summary:**
[1 paragraph explaining the fix, with before/after pattern]

## Prevention

<!--
Concrete actions to prevent this class of incident from recurring.
-->

### Monitoring improvements

- [ ] [e.g., Add swap usage panel to Grafana `Cluster Nodes` dashboard]
- [ ] [e.g., Add Prometheus alert: `node_memory_SwapFree_bytes < 1GB` → Mattermost]

### Code / process improvements

- [ ] [e.g., Add pre-commit lint rule: flag `.extend()` inside unbounded loops]
- [ ] [e.g., Review all `list` accumulation patterns in ingestion code]

### Documentation

- [ ] [e.g., Add "Avoid unbounded memory accumulation" to `.agents/rules/`]
- [ ] [e.g., Postmortem filed as `docs/postmortem/PM-XXX-slug.md`]

## Lessons Learned

<!--
What did we learn that applies beyond this specific incident?
-->

- [Lesson 1]
- [Lesson 2]
- [Lesson 3]

## References

- [e.g., Grafana dashboard: `grafana.stan-buren.ru` → `ENTSOE` → `Cluster Nodes`]
- [e.g., Related PR: `https://github.com/stan-buren/entsoe-pipeline/pull/NN`]
- [e.g., Related ADR: `docs/adr/ADR-XXX-title.md`]
- [e.g., Relevant Prometheus metrics: `node_memory_SwapFree_bytes`, `node_memory_MemAvailable_bytes`]
