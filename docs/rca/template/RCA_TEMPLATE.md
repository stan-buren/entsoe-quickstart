# RCA-[RCA #]: [Concise Incident Title]

## Metadata

**Status:** [Draft | In Review | Approved | Superseded]
**Date:** YYYY-MM-DD
**Incident Date:** YYYY-MM-DD HH:MM TZ
**Severity:** [Critical | Major | Minor]
**Duration:** Xh Ym
**Impact:** [One sentence: systems, users, or data affected.]
**Author:** @handle
**Reviewers:** @handle1, @handle2

---

## Problem Statement
<!--
One sentence. What happened. When. Measurable impact.
No analysis — just the observable symptom.

❌ "Pipeline was slow yesterday."
✅ "At 03:00 MSK, MERGE INTO on energyprices table failed with cardinality violation, Spark Connect session deadlocked for 72+ hours, blocking 10 cores and 10 GiB RAM."
-->
[Exact, measurable description of the symptom]

---

## Event Chain
<!--
Reconstructed from logs, alerts, and timestamps.
Every entry is a verified fact — link to the evidence.
-->

```
YYYY-MM-DD HH:MM → [Normal operation / preceding event]
YYYY-MM-DD HH:MM → [First anomaly — alert, log line, user report]
YYYY-MM-DD HH:MM → [Investigation begins]
YYYY-MM-DD HH:MM → [First hypothesis / mitigation attempt]
YYYY-MM-DD HH:MM → [Cascade / escalation / abort]
YYYY-MM-DD HH:MM → [Final state — what the system looks like now]
```

---

## Five Whys
<!--
Each "why" chains strictly from the previous answer. No jumps.
Every answer must have evidence: log excerpt, stack trace, metric, ticket.
If you don't know — the investigation stops until you find the fact.

The golden question: "What physical or system constraint failed at this moment, allowing the error to proceed?"

Answer must be about a process or constraint that failed — NEVER about a person.
-->

### Why #1: [question — replace with the specific question for this level]

[Answer. Concrete. Evidence attached.]

### Why #2: [question]

[Answer. Chains strictly from answer #1. No jumps.]

### Why #3: [question]

[Answer. Chains strictly from answer #2.]

### Why #4: [question]

[Answer. Chains strictly from answer #3.]

### Why #5: [question — ROOT CAUSE]

[Answer. Must be a broken process or missing constraint you can fix.
If the answer points outside your zone of control, go back to Why #4.]

<!-- Optional branches — add if the incident had multiple contributing factors. Same format as above. -->

---

## Summary
<!--
Read bottom-up with "therefore" between each link.
If any transition feels forced, the chain is broken — re-investigate.
-->

```
[Root cause from Why #5]
    ↓ therefore
[Why #4 answer]
    ↓ therefore
[Why #3 answer]
    ↓ therefore
[Why #2 answer]
    ↓ therefore
[Why #1 answer]
    ↓ therefore
[Problem statement — the symptom]
```

---

## Action Items
<!--
Every action must trace to a root cause (Why #4–5) or a gap.
Every action must have @owner and deadline.
-->

### Immediate (hours — contain, restore service)

- [ ] [Action description] — @owner, due YYYY-MM-DD

### Short-Term (days — prevent this specific cause from recurring)

- [ ] [Action description] — @owner, due YYYY-MM-DD

### Long-Term (weeks — systemic process change)

- [ ] [Action description] — @owner, due YYYY-MM-DD

---

## Lessons Learned
<!--
One takeaway per bullet. Must change how the team designs, builds, or operates.
-->

- [Key takeaway]
- [Process change that prevents this class of problem]

---

## References

- Incident Slack thread: [link]
- Fix PR(s): [link]
- Related postmortem: [PM-XXX](../postmortem/PM-XXX-title.md) — if one exists
- Related ADR: [ADR-XXX](../adr/ADR-XXX-title.md) — if architectural change resulted
