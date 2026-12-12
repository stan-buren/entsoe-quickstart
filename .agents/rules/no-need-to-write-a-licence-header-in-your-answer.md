---
trigger: always_on
---

# DO NOT include Apache 2.0 license headers

A pre-commit hook (`apply_license.py`) automatically adds the Apache 2.0 license
header to every `.py` file before commit. You do NOT need to write it.

## Rules

- **NEVER** include a license header (`Copyright 2026 Stanislav Burundukov` etc.)
  in any code you write — not in source files, not in tests, not in configs.
- **NEVER** include `# Licensed under the Apache License` block in your answers.
- The pre-commit hook adds the header automatically. Writing it by hand burns
  tokens for zero value.
- If you are writing a NEW file (`write` tool), omit the license header entirely.
  If you are editing an EXISTING file (`edit` tool), leave the existing header
  untouched — never remove it, never duplicate it.

## Why

Token economy. The license header is ~15 lines / ~600 characters. Over many
files, this adds up to thousands of wasted tokens. The hook handles it.
