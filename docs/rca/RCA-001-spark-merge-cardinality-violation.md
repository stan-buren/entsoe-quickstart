# RCA-001 — Spark Merge Cardinality Violation Deadlock

## Metadata

**Status:** Draft
**Date:** 2026-08-05
**Incident Date:** 2026-08-05 03:00 MSK
**Severity:** Major
**Duration:** 72h+ (ongoing)
**Impact:** Spark Connect application deadlocked, blocking 10 cores and 10 GiB RAM across the entire cluster. ENTSO-E staging pipeline paralyzed since Aug 2.
**Author:** @stan_buren
**Reviewers:** TBD

---

## Problem Statement

At 03:00 MSK on 2026-08-05, a MERGE INTO operation on Iceberg table `energyprices_12_1_d_r3` failed with `MERGE_CARDINALITY_VIOLATION`, causing the Spark Connect session `app-20260802111013-0002` to deadlock. The application has been stuck in RUNNING state for 72+ hours, consuming 10 cores and 10 GiB RAM without making progress.

---

## Event Chain

```
2026-08-02 11:10 → Application app-20260802111013-0002 launched (Spark Connect server, user donald_trump)
2026-08-02 11:10 → 10 cores allocated across 2 workers: HP (6 cores, 6 GiB) + Dell (4 cores, 4 GiB)
    ...
2026-08-05 03:00 → Stage 44.0 begins: MERGE INTO energyprices_12_1_d_r3 via Iceberg SparkWrite
2026-08-05 03:00 → Executor 3 (Dell) encounters MERGE_CARDINALITY_VIOLATION on tasks 249 and 250
2026-08-05 03:00 → Driver cancels Stage 44.0 — reason: "ON condition matched single target row with multiple source rows"
2026-08-05 03:00 → Iceberg DataAndMetadataWritingSparkTask enters abort path (finally block)
2026-08-05 03:00 → abort commit calls S3FileIO.deleteFile() for staging cleanup
2026-08-05 03:00 → AWS SDK InterruptMonitor detects Thread.interrupt() flag → SdkInterruptedException
2026-08-05 03:00 → Iceberg retry logic (Tasks.java:413) re-attempts delete — immediately interrupted again
2026-08-05 03:00 → Executor 3 logs ERROR: "Aborted commit for partition 7 (task 250, attempt 2)" and goes silent
2026-08-05 03:01 → SerializableTableWithSize: "Releasing resources" × 3 — no further activity
2026-08-05 12:11 → Application still RUNNING, 72.1h duration, all 10 cores in use
```

---

## Five Whys

### Why #1: Why is the application deadlocked?

**The Spark Connect server did not terminate after stage 44.0 was cancelled.**

Stage was cancelled by the driver, executors killed tasks 249 and 250, but the SparkContext remained alive. In batch mode, a failed job kills the entire context. Spark Connect — a persistent long-lived session — is designed so that one failed query does not crash the server. However, here the session entered a state where resources are held but no new queries can proceed: the abort handler is stuck in an infinite retry loop, blocking the driver thread that should process the failure and release resources.

Evidence: Spark Master UI shows `app-20260802111013-0002` as RUNNING with 72.1h duration. All 10 cores still allocated. Spark Connect port 4040 still responds on ASUS.

### Why #2: Why didn't the abort handler complete?

**Iceberg's abort handler entered a nested interruption deadlock between Spark cancellation and S3 cleanup.**

The chain:

1. Spark cancels the stage → sends `Thread.interrupt()` to all task threads
2. Iceberg `DataAndMetadataWritingSparkTask` enters its `finally` block and attempts abort commit
3. Abort commit calls `S3FileIO.deleteFile()` to clean up uncommitted staging files from S3
4. AWS SDK `InterruptMonitor.checkInterrupted()` detects the interrupt flag (still set from step 1) and throws `SdkInterruptedException`
5. Iceberg `Tasks.java:413` retry logic catches the exception and re-attempts the delete
6. `InterruptMonitor` again finds the flag → throws again
7. Infinite loop: retry → interrupt → retry — without ever clearing `Thread.interrupted()`

Evidence: executor 3 stderr shows `SdkInterruptedException` at `InterruptMonitor.checkInterrupted()`, chained through `S3FileIO.deleteFile()` → `RollingFileWriter.close()` → `DataAndMetadataWritingSparkTask.abort()`.

### Why #3: Why wasn't the interrupt flag cleared before cleanup?

**None of the three components implements the `interrupted flag → clear → cleanup → re-interrupt` pattern.**

This is a gap at the intersection of three projects:

| Component | Expected behavior | Actual behavior |
|-----------|-------------------|-----------------|
| **Spark** | Cancel the task, allow cleanup to complete | Interrupts everything, including cleanup |
| **Iceberg** | Run cleanup in `finally` without interruption | Calls S3 API without protecting against the interrupt flag |
| **AWS SDK** | Detect interruption and report | Throws exception but does NOT clear the flag |

The correct pattern — missing from Iceberg's `RollingFileWriter.close()` and `S3FileIO.deleteFile()` — is:

```java
boolean wasInterrupted = Thread.interrupted(); // clear + check
try {
    s3.deleteFile(path); // now without the flag
} finally {
    if (wasInterrupted) Thread.currentThread().interrupt(); // restore
}
```

Evidence: stack trace directly shows the call path: `DataAndMetadataWritingSparkTask.run()` → `abort()` → `RollingFileWriter.close()` → `S3FileIO.deleteFile()` → `InterruptMonitor.checkInterrupted()`. No `Thread.interrupted()` call exists anywhere in this chain.

### Why #4: Why did we enter the abort path in the first place?

**The MERGE INTO failed with `MERGE_CARDINALITY_VIOLATION` — the source dataset contained duplicate rows matching the same ON key.**

```
The ON search condition of the MERGE statement matched a single row
from the target table with multiple rows of the source table.
SQLSTATE: 23K01
```

The source CTE (fed to the `USING` clause of MERGE) contained multiple rows with identical merge key values, each matching the same target row. Iceberg (and the SQL standard) cannot determine which source row to apply — update, delete, or ignore. This is a data integrity error.

Evidence: executor 3 stderr: `Stage cancelled: [MERGE_CARDINALITY_VIOLATION] The ON search condition of the MERGE statement matched a single row from the target table with multiple rows of the source table.`

### Why #5: Why did the source data contain duplicates? — ROOT CAUSE

**The ETL pipeline lacks a defensive data quality gate between ingestion and MERGE.**

Three specific gaps:

1. **No deduplication before MERGE.** The source CTE does not include `QUALIFY ROW_NUMBER() OVER (PARTITION BY <merge_keys> ORDER BY <criterion>) = 1` or an equivalent `GROUP BY` to guarantee key uniqueness. The MERGE blindly trusts the input data.

2. **No pre-merge validation.** There is no assertion like:
   ```sql
   SELECT merge_key, COUNT(*) FROM source GROUP BY merge_key HAVING COUNT(*) > 1
   ```
   that would fail early with a clear error before reaching the MERGE.

3. **No idempotency protection at the orchestrator level.** If the ingestion step was re-triggered (replaying data) or the upstream source sent duplicates, this is not detected until the MERGE itself fails — at which point the transaction is already in flight and cleanup is attempted.

Evidence: the error manifested at the Iceberg MERGE level (deep in the write path), not at the data ingestion level. No upstream check exists in the staging DAG code at `src/entsoe_pipeline/lakehouse/core/merge_to_iseberg.py`.

---

## Summary

```
No deduplication / pre-merge validation in ETL pipeline
    ↓ therefore
Source data contains duplicate merge keys
    ↓ therefore
MERGE_CARDINALITY_VIOLATION — Iceberg rejects ambiguous MERGE
    ↓ therefore
Spark driver cancels Stage 44.0, fires Thread.interrupt()
    ↓ therefore
Iceberg abort handler hits S3 delete with interrupt flag still set
    ↓ therefore
Infinite retry loop: SdkInterruptedException → retry → SdkInterruptedException
    ↓ therefore
Spark Connect session deadlocked, 10 cores + 10 GiB lost for 72+ hours
```

---

## Action Items

### Immediate (hours — contain, restore service)

- [ ] Kill application `app-20260802111013-0002` via Spark Master UI or `spark-submit --kill` — @stan_buren, due 2026-08-05
- [ ] Check for orphaned staging files in `s3://lakehouse-tables/staging/energyprices_12_1_d_r3/` — @stan_buren, due 2026-08-05
- [ ] Verify cluster resources are released (cores/memory return to pool) — @stan_buren, due 2026-08-05

### Short-Term (days — prevent this specific cause from recurring)

- [ ] Add `QUALIFY ROW_NUMBER() OVER (PARTITION BY <merge_keys> ORDER BY <criterion>) = 1` in source CTE of `merge_to_iseberg.py` — @stan_buren, due 2026-08-07
- [ ] Add pre-merge assertion: if `COUNT(DISTINCT merge_key) != COUNT(*)` in source → fail with clear error BEFORE MERGE — @stan_buren, due 2026-08-07

### Long-Term (weeks — systemic process change)

- [ ] Replace MERGE with `INSERT OVERWRITE` or `CREATE OR REPLACE` for full partition rewrites — idempotent by nature in Iceberg — @stan_buren, due 2026-08-14
- [ ] Enable `spark.sql.adaptive.enabled=true` and `spark.sql.adaptive.coalescePartitions.enabled=true` to reduce staging file count — @stan_buren, due 2026-08-14
- [ ] File upstream bug report with Apache Iceberg: abort path should clear interrupt flag before S3 cleanup — @stan_buren, due 2026-08-21

---

## Lessons Learned

- **Spark Connect sessions survive job failures by design — but that means a stuck abort handler blocks the entire cluster indefinitely.** Every Spark Connect job with Iceberg writes needs a timeout + forced kill wrapper.
- **MERGE_CARDINALITY_VIOLATION is a data quality problem, not a Spark problem.** The fix is deduplication in the ETL, not changing Spark config.
- **`Thread.interrupt()` flag is sticky across libraries.** Any `finally` block performing I/O after cancellation MUST clear and restore it. This is missing from Iceberg → AWS SDK integration.
- **Every MERGE INTO should be preceded by an assertion on source key uniqueness.** Failing late (inside Iceberg's write path) means cleanup is attempted under cancellation — the worst possible context.

---

## References

- Spark Master UI: `http://192.168.0.131:8080` — application `app-20260802111013-0002`
- Executor 3 stderr logs: `http://192.168.0.210:8081/logPage/?appId=app-20260802111013-0002&executorId=3&logType=stderr`
- MERGE implementation: `src/entsoe_pipeline/lakehouse/core/merge_to_iseberg.py`
- Staging DAG: `dags/staging.py`
