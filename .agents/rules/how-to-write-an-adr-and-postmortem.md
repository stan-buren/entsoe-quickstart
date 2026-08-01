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
