---
trigger: manual
---

# How to Write an Architecture Decision Record (ADR)

## When to write an ADR

Write an ADR when you make any of the following decisions:

- Choosing or replacing a technology/library/orchestrator
- Changing the architectural pattern (Clean Architecture, medallion layers)
- Adopting or removing an infrastructure component
- Making a trade-off that will affect multiple parts of the system
- Reversing or superseding a previous architectural decision

**Do NOT write an ADR for:** bug fixes, small refactors, config changes, adding a single function, incident postmortems.

## Where files live

- **Template:** `docs/adr/template/ADR_TEMPLATE.md`
- **Active ADRs:** `docs/adr/ADR-XXX-descriptive-title.md` (XXX = next sequential number, 3-digit zero-padded)
- **Validator:** `tests/pre_commit/validate_adrs.py`

## Step-by-step

### 1. Determine the next ADR number

```bash
ls docs/adr/ADR-*.md | sort | tail -1
# e.g., ADR-010-dynamic-schema-inference-fallback.md → next is ADR-011
```

### 2. Copy the template

```bash
cp docs/adr/template/ADR_TEMPLATE.md docs/adr/ADR-011-title-here.md
```

### 3. Fill in every section

The template has **27 required sections** validated by `validate_adrs.py`. ALL of them must be filled in. The validator checks:

- Filename format: `ADR-XXX-descriptive-title.md` (XXX matches title)
- Status: one of `Proposed`, `Accepted`, `Rejected`, `Deprecated`, or `Superseded by ADR-XXXX`
- Version/Date: `vX.Y / YYYY-MM-DD` format
- All `##` headings from the template are present
- No unreplaced `[placeholder]` tokens remain
- No boilerplate like `vX.Y / YYYY-MM-DD` or `[Proposed | Accepted | ...]` remains

### 4. Define the decision framework (scoring matrix)

The template includes a weighted scoring matrix under `### Decision Framework`. This is required — it provides quantitative justification. Use criteria relevant to your decision (Solution Leverage, Developer Velocity, Image Size, Migration Effort, etc.). Weights must sum to 100%.

### 5. Write the design section with real code

The `### Implementation Details` subsection must contain actual code snippets showing the change. Use `**In `src/path/file.py`:**` format. Show "before and after" if it clarifies the change.

### 6. Write the testing section

The `## Testing` section must contain skeleton test code. It doesn't need to be a full test suite — enough detail for another engineer to write the tests.

### 7. Validate

```bash
uv run python tests/pre_commit/validate_adrs.py
```

Must pass with `✅ All ADRs conform to the template guidelines and have consistent IDs`.

## Common pitfalls

- **`[text]` in code blocks:** The validator skips content inside ``` fences. Put code examples in fenced blocks.
- **`[text]` in prose:** The regex catches ANY `[text]` not followed by `(...)`. Avoid bracket-wrapped text unless it's a valid link `[text](url)` or an ADR reference `[ADR-001]`.
- **`[kestra]`, `[test]`, `[IOP]` etc:** These look like placeholders to the validator. Use backticks `` `kestra` `` or describe without brackets.
- **Missing headings:** The validator extracts ALL `##` headings from the template and requires them all. If you add a new section, it's fine — extra headings are allowed. But you can't skip any template heading.

## After the ADR is accepted

- Run `uv run python tests/pre_commit/validate_adrs.py` again to confirm
- Commit the ADR alongside the code changes it documents
- If the ADR supersedes a previous one, update the old ADR's status to "Superseded by ADR-XXX"

---

# How to Write an Incident Postmortem (PM)

## When to write a postmortem

Write a postmortem for any incident that:

- Caused service degradation or outage (even if internal-only)
- Exhausted system resources (OOM, disk full, CPU saturation)
- Required manual intervention to restore normal operation
- Exposed a gap in monitoring, alerting, or code review
- Taught a lesson worth documenting for future engineers

**Do NOT write a postmortem for:** planned maintenance, routine errors that self-resolved, minor config fixes with no user impact.

## Where files live

- **Template:** `docs/postmortem/template/POSTMORTEM_TEMPLATE.md`
- **Active postmortems:** `docs/postmortem/PM-XXX-descriptive-slug.md` (XXX = next sequential number, 3-digit zero-padded)
- **Validator:** `tests/pre_commit/validate_postmortem.py`

## Step-by-step

### 1. Determine the next PM number

```bash
ls docs/postmortem/PM-*.md 2>/dev/null | sort | tail -1
# e.g., PM-003-oom-refresh-fms-metadata.md → next is PM-004
# No files yet → start with PM-001
```

### 2. Copy the template

```bash
cp docs/postmortem/template/POSTMORTEM_TEMPLATE.md docs/postmortem/PM-001-title-slug.md
```

### 3. Fill in every section

The template has **9 required sections** validated by `validate_postmortem.py`. ALL of them must be filled in. The validator checks:

- Filename format: `PM-XXX-descriptive-slug.md` (XXX matches title)
- Severity: one of `Critical`, `High`, `Medium`, `Low`
- Status: one of `Open`, `Investigating`, `Resolved`, `Closed`
- Date of Incident: `YYYY-MM-DD` format (required)
- Date Resolved: `YYYY-MM-DD` format (optional, validated if present)
- All `##` headings from the template are present
- No unreplaced `[placeholder]` tokens remain outside code blocks
- No template boilerplate remains (e.g., `[Critical | High | Medium | Low]`, `[e.g., ...]`)

### 4. Fill the Timeline honestly

The timeline is the heart of a postmortem. Include:
- When the incident started
- When and how it was detected
- When root cause was identified
- When the fix was deployed
- When systems returned to normal

Times in UTC+3 (Moscow). Be precise — timestamps make the timeline credible.

### 5. Quantify the Impact

Use concrete numbers, not adjectives:
- ❌ "pipeline was slow"
- ✅ "swap usage reached 10 GB, 3 Airflow workers killed by OOM killer"

### 6. Document Prevention

Every postmortem MUST have at least one concrete prevention item — a checkbox task that can be assigned and tracked. Example:

```markdown
- [ ] Add swap usage panel to Grafana `Cluster Nodes` dashboard
- [ ] Add Prometheus alert: `node_memory_SwapFree_bytes < 1GB` → Mattermost
```

### 7. Validate

```bash
uv run python tests/pre_commit/validate_postmortem.py
```

Must pass with `✅ All postmortems conform to the template and have consistent IDs`.

## Common pitfalls

- **Leaving `[e.g., ...]` in the text:** The validator flags ANY bracket-wrapped text not followed by `(...)`. Replace all examples with real content.
- **Missing Timeline:** The timeline table is a required section. If exact times are unknown, use approximate times and note uncertainty.
- **Empty Prevention checklist:** A postmortem without prevention items is incomplete. At minimum, add a monitoring improvement.
- **ADR vs Postmortem confusion:** ADR = decision BEFORE building. Postmortem = analysis AFTER incident. If you're documenting *why you chose approach X*, write an ADR. If you're documenting *what broke and how you fixed it*, write a postmortem.

## Reference: Postmortem file checklist

- [ ] Filename: `PM-XXX-descriptive-slug.md` (XXX matches title)
- [ ] `# PM-XXX: ...` first line matches filename number
- [ ] Severity: `Critical`, `High`, `Medium`, or `Low`
- [ ] Status: `Open`, `Investigating`, `Resolved`, or `Closed`
- [ ] Date of Incident: `YYYY-MM-DD`
- [ ] Date Resolved: `YYYY-MM-DD` (or blank if unresolved)
- [ ] All 9 template headings present (run validator to check)
- [ ] Timeline table filled with actual events
- [ ] No `[placeholder]` tokens remain outside code blocks
- [ ] No template boilerplate remains
- [ ] At least one concrete Prevention checkbox
- [ ] `✅ All postmortems conform...` from validator

## Reference: ADR file checklist

- [ ] Filename: `ADR-XXX-descriptive-title.md` (XXX matches title)
- [ ] `# ADR-XXX: ...` first line matches filename number
- [ ] Status: `Proposed` or `Accepted`
- [ ] Version/Date: `v1.0 / YYYY-MM-DD`
- [ ] All 27 template headings present (run validator to check)
- [ ] No `[placeholder]` tokens remain outside code blocks
- [ ] No template boilerplate remains
- [ ] Scoring matrix filled with weights summing to 100%
- [ ] Code snippets under `### Implementation Details`
- [ ] Skeleton tests under `## Testing`
- [ ] `✅ All ADRs conform...` from validator

---

# How to Write a Root Cause Analysis (RCA)

## When to write an RCA

Write an RCA when:

- An incident had duration > 1 hour or caused SLA breach
- The root cause is unclear — multiple systems, teams, or layers involved
- A previous fix didn't work (there's likely a second branch you missed)
- The incident could recur without a systemic fix
- The postmortem's "Root Cause" section isn't deep enough

**Do NOT write an RCA for:** trivial one-off errors with no systemic cause, incidents where the postmortem already captures sufficient causal depth, cosmetic issues with zero impact.

## RCA vs Postmortem

| Postmortem | RCA |
|---|---|
| Tells **what** happened | Tells **why** it happened |
| Timeline + impact + fix | Five Whys causal chain |
| Audience: stakeholders, management | Audience: engineers, SRE |
| Focus: restore service, prevent recurrence | Focus: find the broken process |

Rule: every non-trivial postmortem should have an RCA. The postmortem's "Root Cause" section IS the five whys — either inline or via reference.

## Where files live

- **Template:** `docs/rca/template/RCA_TEMPLATE.md`
- **Active RCAs:** `docs/rca/RCA-XXX-descriptive-slug.md` (XXX = next sequential number, 3-digit zero-padded)
- **Validator:** `tests/pre_commit/validate_rcas.py`

## Step-by-step

### 1. Determine the next RCA number

```bash
ls docs/rca/RCA-*.md 2>/dev/null | sort | tail -1
# e.g., RCA-001-spark-merge-deadlock.md → next is RCA-002
# No files yet → start with RCA-001
```

### 2. Copy the template

```bash
cp docs/rca/template/RCA_TEMPLATE.md docs/rca/RCA-001-title-slug.md
```

### 3. Fill in every section

The template has **8 required sections** validated by `validate_rcas.py`. ALL of them must be filled in. The validator checks:

- Filename format: `RCA-XXX-descriptive-slug.md` (XXX matches title)
- Status: one of `Draft`, `In Review`, `Approved`, `Superseded`
- Severity: one of `Critical`, `Major`, `Minor`
- Date: `YYYY-MM-DD`
- Incident Date: `YYYY-MM-DD HH:MM TZ`
- All `##` headings from the template are present
- Five Whys section has ≥ 5 `### Why #N:` headings
- Summary section contains `↓ therefore` chain
- All three action item categories present (Immediate, Short-Term, Long-Term)
- No unreplaced `[placeholder]` tokens remain outside code blocks
- No template boilerplate remains

### 4. Write the Event Chain from logs

The event chain is reconstructed from timestamps. Every entry must be a verified fact. Use log grep, Spark UI, Prometheus, Grafana — whatever has the data.

### 5. Ask Why #1 through Why #5

Each "why" chains strictly from the previous answer. No jumps. Each answer must have evidence.

The golden question: *"What physical or system constraint failed at this moment, allowing the error to proceed?"*

- Never answer with guesses — go to logs, code, or metrics
- Never answer with a person's name (Rule 3: find the broken process)
- Stop when the answer is a process you can change (actionable)
- If you need > 5 whys, go deeper. If root is clear at 4, stop.

### 6. Check for branches

After the main branch, ask: *"Would fixing only this root cause have prevented the incident entirely?"*

If no — you have branches. Unpack ALL of them. Serious incidents are almost always multi-cause.

### 7. Run the "therefore" test

Read the chain bottom-up, inserting "therefore" between each link. If any transition sounds absurd — the chain is broken. Re-investigate.

### 8. Write action items traceable to root causes

Every action item must:
- Trace to a Why #4–5 root cause
- Have `@owner` (a real person, not a team)
- Have a deadline
- Fall into exactly one of Immediate / Short-Term / Long-Term

### 9. Validate

```bash
uv run python tests/pre_commit/validate_rcas.py
```

Must pass with `✅ All RCAs conform to the template and have consistent IDs`.

## Common pitfalls

- **Stopping at Why #3:** "Human error" or "bug in library" are intermediate whys, not root causes. Ask: what process allowed the human error? What fallback should have caught the library bug?
- **No evidence:** Every Why answer must cite a log line, stack trace, metric, or ticket. "Probably" is not evidence.
- **Missing branches:** If the incident involved multiple systems or layers, you likely have branches. Ask "would fixing only branch A have prevented this?"
- **Vague action items:** "Improve monitoring" is not an action. "Add Prometheus alert: spark_app_duration > 3600 → Mattermost" is an action.
- **Postmortem vs RCA confusion:** If you're writing a timeline and impact summary → Postmortem. If you're drilling into WHY with a causal chain → RCA. They complement each other.

## Reference: RCA file checklist

- [ ] Filename: `RCA-XXX-descriptive-slug.md` (XXX matches title)
- [ ] `# RCA-XXX: ...` first line matches filename number
- [ ] Status: `Draft`, `In Review`, `Approved`, or `Superseded`
- [ ] Severity: `Critical`, `Major`, or `Minor`
- [ ] Date: `YYYY-MM-DD`
- [ ] Incident Date: `YYYY-MM-DD HH:MM TZ`
- [ ] All 8 template headings present (run validator to check)
- [ ] Event chain: every entry is a verified fact
- [ ] Five Whys: ≥ 5 `### Why #N:` headings with evidence
- [ ] Summary: `↓ therefore` chain flows logically
- [ ] Action items: all three categories, each with @owner and deadline
- [ ] No `[placeholder]` tokens remain outside code blocks
- [ ] No template boilerplate remains
- [ ] `✅ All RCAs conform...` from validator
