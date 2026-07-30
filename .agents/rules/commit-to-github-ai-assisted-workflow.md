---
trigger: manual
---

# AI-Assisted Commit-to-GitHub Workflow

This document describes the end-to-end workflow for committing changes, pushing to GitHub, and creating a Pull Request — with AI assistance. Every step is designed to work within this repo's pre-commit/pre-push hook pipeline, SSOT configuration system, and Clean Architecture conventions.

---

## 1. Before You Commit: Know the Gates

### Commit-time hooks (run automatically via `pre-commit`)
These MUST all pass before `git commit` succeeds:

| Hook | What it checks | If it fails |
|---|---|---|
| `enforce-license-headers` | Apache 2.0 header on every `.py` file | Add missing header |
| `check-dead-code` | Unused imports and symbols | Remove dead code |
| `validate-adrs` | ADR document structure | Fix ADR formatting |
| `check-duplicate-tests` | Duplicate test function names | Rename duplicates |
| `ruff-check` | Ruff linting (DTZ, S310, RUF, etc.) | Fix lint errors or add `# noqa` |
| `ruff-format` | Ruff auto-formatting | Auto-fixed; re-stage |
| `yaml-format` | YAML formatting via `ruamel.yaml` | Auto-fixed; re-stage |

**Ruff auto-fix pattern:** When `ruff-format` or `ruff-check` modifies files, the commit is BLOCKED. You MUST `git add -A` and re-commit. The second attempt will succeed.

### Push-time hooks (run automatically via `pre-push`)
These MUST all pass before `git push` succeeds:

| Hook | What it checks | If it fails |
|---|---|---|
| `ruff-check` | Same linting as commit-time | Fix errors |
| `ruff-format` | Same formatting as commit-time | Fix errors |
| `run-tests` | Full test suite + 80% coverage (`--cov-fail-under=80`) | Write tests or use `--no-verify` with user approval |

### Bypassing coverage on push
If the user explicitly chooses to skip coverage (e.g., "отправь без coverage"), use:
```bash
git push origin feat/branch-name --no-verify
```
Never skip hooks without the user's explicit instruction.

---

## 2. Squashing Multiple Commits into One

When a branch has accumulated multiple WIP or incremental commits:

```bash
# 1. Find the merge-base with main
git log --oneline feat/branch-name --not main

# 2. Soft reset to main (keeps all changes staged)
git reset --soft main

# 3. Create one atomic Conventional Commit
git commit -m "feat(scope): summary of all changes

- bullet list of key changes
- each bullet describes one logical unit
- use feat(scope): or fix(scope): prefix"
```

Use Conventional Commit prefixes: `feat(scope):`, `fix(scope):`, `refactor(scope):`, `docs:`, `chore:`.

---

## 3. Force-Pushing a Squashed Branch

After rewriting history (soft reset + new commit):
```bash
git push -u origin feat/branch-name --force
```

Force-push is safe ONLY when:
- The branch has never been pushed before (no one could have pulled it)
- Or the user explicitly approves it

---

## 4. Common Pre-Commit Failures and Fixes

### Mid-file imports (`test_source_imports.py` fails)
Error: `import of 'X' is inside a function`

Fix: Add the file to `ALLOWED_MID_FILE_IMPORTS` in `tests/test_source_imports.py`. Pattern:
```python
"your_file.py": {"entsoe_pipeline.config.paths"},  # config circular deps
"your_file.py": {"pyspark.sql.functions"},          # lazy Spark loading
```

### Config mirror mismatch (`test_config_mirror.py` fails)
Error: `Active configuration files {'namespaces.yml'} are missing their template counterparts in config_env_example/`

Fix: Every file in `config_env/` MUST have a matching template in `config_env_example/` with:
- Same data structure (example values instead of real ones)
- Same metadata block (letter-for-letter identical descriptions)

### Config metadata validation (`test_config_metadata.py` fails)
Error: `Parameter 'X' is missing from the 'metadata' block` or `Description too short (< 150 chars)`

Fix: Every parameter key under the main section MUST have a metadata entry with:
- `description:` — at least 150 characters
- `examples:` — at least 1 entry (2 recommended)
- `default:` — a sensible example value
- `type:` — one of `string`, `integer`, `object`

This test checks `config_env_example/` files, NOT `config_env/`. So fix the EXAMPLE template.

---

## 5. Writing Tests for New Code

### When to write tests
- Write tests when the user explicitly requests them
- Write tests to reach 80% coverage if the push hook blocks you
- Do NOT write tests for throwaway experiments or investigations

### Test pattern (AAA — Arrange, Act, Assert)
Reference: `.agents/workflows/writing-tests.md` and `.agents/artifacts/3a_arrange_act_assert.md`

```python
"""Short module docstring."""

from __future__ import annotations
from unittest.mock import MagicMock, patch
import pytest

class TestMyModule:
    """Tests for my_module functionality."""

    @patch("entsoe_pipeline.my_module.dependency")
    def test_my_function_success(self, mock_dep: MagicMock) -> None:
        """Verify my_function returns expected result."""
        # Arrange
        mock_dep.return_value = "mocked_value"

        # Act
        result = my_function("input")

        # Assert
        assert result == "expected_output"
        mock_dep.assert_called_once_with("input")
```

Key conventions:
- License headers are added automatically by pre-commit hook — do NOT write them.
- `from __future__ import annotations`
- `@patch("full.module.path")` for mocking (preferred over `monkeypatch` for function-level mocks)
- `monkeypatch` for environment/path overrides
- `tmp_path` fixture for isolated filesystem
- Type annotations on all functions: `def test_foo() -> None:`
- `MagicMock` for mock assertions (`assert_called_once_with`, `assert_not_called`)
- `pytest.raises` for error paths
- `# ====` comment dividers for grouping

### Existing patterns to copy
- **Config dataclass tests:** `tests/test_config_loader.py` (fixtures + monkeypatch + tmp_path)
- **Mocked API tests:** `tests/test_api_client.py` (@patch decorators)
- **Error path tests:** `tests/test_preflight_core.py` (pytest.raises)
- **Source import quality gates:** `tests/test_source_imports.py` (AST-based audit)

---

## 6. Config Files: What Gets Updated

When you add a new SSOT config (e.g., `spark.yml`, `namespaces.yml`):

### Files to create/update (in order)

1. **`config_env/<name>.yml`** — active configuration with real values
2. **`config_env_example/<name>.yml`** — template with example values, identical metadata
3. **`src/entsoe_pipeline/config/core/<name>.py`** — frozen dataclass with `_from_yaml()`
4. **`src/entsoe_pipeline/config/core/__init__.py`** — export the class
5. **`src/entsoe_pipeline/config/config_loader.py`** — add `get_<name>_config()` cached function
6. **`src/entsoe_pipeline/__init__.py`** — export the getter function
7. **`tests/test_source_imports.py`** — whitelist if the dataclass uses mid-file imports
8. **`tests/test_config_loader.py`** — add a test for the new getter (if user wants tests)
9. **`tests/test_init_imports.py`** — add new export to expected list

SSOT config guide: `.agents/rules/config_env-and-config-are-your-SSOT-for-configs.md`

---

## 7. Creating a Pull Request

PR format follows the established pattern (example: `entsoe-quickstart#23`):

### Title
`feat(scope): imperative mood summary`

### Body sections
1. **Summary** — 2-4 sentences on what and why
2. **Features** — A-H subsections with **[NEW]**, **[MODIFY]**, **[DELETE]** tags
3. **Refactoring & Cleanup** — renames, deletions, moved files
4. **Tests** — new tests, updated tests, deleted tests
5. **Documentation & ADRs** — new ADRs, updated docs
6. **Configuration & Infrastructure** — config changes, Docker, CI/CD
7. **Verification Results** — test pass count, lint status, coverage %
8. **How to Verify** — commands to reproduce
9. **Breaking Changes** — API changes, config key renames

### Creating via MCP
```json
{
  "owner": "stan-buren",
  "repo": "entsoe-quickstart",
  "title": "feat(scope): summary",
  "head": "feat/branch-name",
  "base": "main",
  "body": "PR description markdown..."
}
```

Use `xd://mcp__github_create_pull_request` for MCP-based creation.

---

## 8. After Merge: Local Cleanup

```bash
git checkout main
git pull origin main
git branch -d feat/branch-name
```

No extraneous local branches. Main stays clean.

---

## 9. Reference: All Relevant Files

### Rules (always loaded)
- `.agents/rules/our-git-development-workflow.md` — branch lifecycle, PR merge workflow
- `.agents/rules/config_env-and-config-are-your-SSOT-for-configs.md` — SSOT config loading
- `.agents/rules/our-src-software-design-architecture.md` — Clean Architecture layers
- `.agents/rules/how-to-run-tests.md` — test commands

### Artifacts (on-demand)
- `.agents/artifacts/commits_giide/how_to_write_a_git_commit_message.md` — 7 rules of commit messages
- `.agents/artifacts/commits_giide/use_wip_technique.md` — WIP commit technique
- `.agents/artifacts/commits_giide/how_to_write__a_production_grade_and_enterprise_standard_commit.md` — enterprise commit standards
- `.agents/artifacts/3a_arrange_act_assert.md` — AAA test pattern

### Workflows
- `.agents/workflows/writing-tests.md` — when and how to write tests
- `.agents/workflows/writing-docstring-and-comments.md` — docstring conventions
- `.agents/workflows/writing-git-commit.md` — commit message conventions

### Key source files
- `tests/test_source_imports.py` — `ALLOWED_MID_FILE_IMPORTS` whitelist
- `tests/test_config_mirror.py` — `config_env/` ↔ `config_env_example/` symmetry
- `tests/test_config_metadata.py` — metadata block validation (150-char descriptions)
- `tests/test_init_imports.py` — public API export verification
- `src/entsoe_pipeline/config/config_loader.py` — all `get_*_config()` functions

---

## 10. Quick Checklist Before Pushing

- [ ] All pre-commit hooks pass (license, dead code, ADRs, duplicates, ruff, yaml)
- [ ] `config_env_example/` mirrors every new `config_env/` file
- [ ] Metadata descriptions are ≥150 chars and match letter-for-letter between active and example
- [ ] Mid-file imports are whitelisted in `test_source_imports.py`
- [ ] Commit message follows Conventional Commits (`feat(scope):`, `fix(scope):`)
- [ ] If pushing with coverage failure, user explicitly approved `--no-verify`
