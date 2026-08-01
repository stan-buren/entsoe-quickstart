# Copyright 2026 Stanislav Burundukov
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Validate Postmortem filename, title consistency, structure, and placeholders.

This pre-commit hook enforces structural and content validation for incident
postmortems. It checks naming conventions, required headings, severity levels,
status values, and unreplaced template boilerplate — mirroring the ADR validator.
"""

import re
import sys

from pathlib import Path

from entsoe_pipeline import POSTMORTEM_DIR, POSTMORTEM_TEMPLATE_PATH

# ── Configuration ──────────────────────────────────────────────────────────
ROOT_DIR = Path(sys.argv[1]) if len(sys.argv) > 1 else POSTMORTEM_DIR
TEMPLATE_PATH = POSTMORTEM_TEMPLATE_PATH

FORBIDDEN_BOILERPLATE = [
    "[Critical | High | Medium | Low]",
    "[Open | Investigating | Resolved | Closed]",
    "YYYY-MM-DD",
    "[e.g.,",
]

VALID_SEVERITIES = {"Critical", "High", "Medium", "Low"}
VALID_STATUSES = {"Open", "Investigating", "Resolved", "Closed"}

# ── Helpers ────────────────────────────────────────────────────────────────


def _get_template_headings(template_file: Path) -> list[str]:
    """Extract second-level headings from the postmortem template."""
    headings: list[str] = []
    if not template_file.exists():
        return headings
    in_code_block = False
    with template_file.open(encoding="utf-8") as f:
        for line in f:
            stripped = line.strip()
            if stripped.startswith("```"):
                in_code_block = not in_code_block
                continue
            if in_code_block:
                continue
            if stripped.startswith("##"):
                headings.append(stripped)
    return headings


def _find_placeholders(content: str) -> list[tuple[int, str]]:
    """Detect unreplaced bracket-enclosed tokens outside code blocks."""
    placeholders: list[tuple[int, str]] = []
    pattern = re.compile(r"\[([^\]]+)\](?!\()")
    in_code_block = False
    for line_num, line in enumerate(content.splitlines(), 1):
        stripped = line.strip()
        if stripped.startswith("```"):
            in_code_block = not in_code_block
            continue
        if in_code_block:
            continue
        if stripped.startswith("<!--") or stripped.endswith("-->"):
            continue
        for match in pattern.finditer(line):
            text = match.group(1).strip()
            if not text or text.lower() in {"x", "/"}:
                continue
            if re.match(r"^PM-\d{3,4}$", text, re.IGNORECASE):
                continue
            placeholders.append((line_num, text))
    return placeholders


# ── Main ───────────────────────────────────────────────────────────────────


def main() -> None:
    """Validate all postmortem markdown files against the template."""
    # 1. Path checks
    if not ROOT_DIR.exists():
        print(f"Postmortem directory not found: {ROOT_DIR}")
        sys.exit(1)

    if not TEMPLATE_PATH.exists():
        print(f"Postmortem template not found: {TEMPLATE_PATH}")
        sys.exit(1)

    required_headings = _get_template_headings(TEMPLATE_PATH)

    ok = True
    issues: list[str] = []

    re_filename = re.compile(r"PM-(\d{3,4})-.*\.md$", re.IGNORECASE)
    re_title = re.compile(r"#\s*PM[-\s]?0*(\d+)\s*:?", re.IGNORECASE)
    re_severity_meta = re.compile(r"\*\*Severity:\*\*\s*(.*)")
    re_status_meta = re.compile(r"\*\*Status:\*\*\s*(.*)")
    re_date_incident = re.compile(r"\*\*Date of Incident:\*\*\s*(.*)")
    re_date_resolved = re.compile(r"\*\*Date Resolved:\*\*\s*(.*)")
    re_date_format = re.compile(r"^\d{4}-\d{2}-\d{2}$")

    # 2. Iterate postmortem files
    for file_path in sorted(ROOT_DIR.iterdir()):
        if not file_path.name.lower().endswith(".md"):
            continue
        if file_path.is_dir():
            continue

        filename = file_path.name

        # A. Filename: PM-XXX-title-slug.md
        m = re_filename.match(filename)
        if not m:
            issues.append(f"Bad filename format: {filename} (expected PM-XXX-slug.md)")
            ok = False
            continue

        file_id = m.group(1).zfill(4)

        try:
            with file_path.open(encoding="utf-8") as fh:
                content = fh.read()

            lines = content.splitlines()
            if not lines:
                issues.append(f"File is empty: {filename}")
                ok = False
                continue

            # B. First-line title must match filename ID
            first_line = lines[0].strip()
            m2 = re_title.match(first_line)
            if not m2:
                issues.append(
                    f"No PM ID in title of {filename}: '{first_line}'"
                )
                ok = False
                continue

            title_id = f"{int(m2.group(1)):04d}"
            if file_id != title_id:
                issues.append(
                    f"ID mismatch in {filename}: "
                    f"filename has PM-{file_id} but title has PM-{title_id}"
                )
                ok = False

            # C. Required headings
            file_headings: list[str] = []
            in_block = False
            for line in lines:
                stripped = line.strip()
                if stripped.startswith("```"):
                    in_block = not in_block
                    continue
                if in_block:
                    continue
                if stripped.startswith("##"):
                    file_headings.append(stripped)

            for heading in required_headings:
                if heading not in file_headings:
                    issues.append(
                        f"Missing required section in {filename}: '{heading}'"
                    )
                    ok = False

            # D. Severity
            sev_match = re_severity_meta.search(content)
            if sev_match:
                severity = sev_match.group(1).strip()
                if severity not in VALID_SEVERITIES:
                    issues.append(
                        f"Invalid Severity in {filename}: '{severity}' "
                        f"(must be one of: {sorted(VALID_SEVERITIES)})"
                    )
                    ok = False
            else:
                issues.append(
                    f"Missing severity in {filename} "
                    "(expected: '**Severity:** [value]')"
                )
                ok = False

            # E. Status
            status_match = re_status_meta.search(content)
            if status_match:
                status_val = status_match.group(1).strip()
                if status_val not in VALID_STATUSES:
                    issues.append(
                        f"Invalid Status in {filename}: '{status_val}' "
                        f"(must be one of: {sorted(VALID_STATUSES)})"
                    )
                    ok = False
            else:
                issues.append(
                    f"Missing status in {filename} "
                    "(expected: '**Status:** [value]')"
                )
                ok = False

            # F. Date of Incident (required)
            di_match = re_date_incident.search(content)
            if di_match:
                di_val = di_match.group(1).strip()
                if not re_date_format.match(di_val):
                    issues.append(
                        f"Invalid Date of Incident in {filename}: '{di_val}' "
                        "(expected YYYY-MM-DD)"
                    )
                    ok = False
            else:
                issues.append(
                    f"Missing Date of Incident in {filename}"
                )
                ok = False

            # G. Date Resolved (optional but validate format if present)
            dr_match = re_date_resolved.search(content)
            if dr_match:
                dr_val = dr_match.group(1).strip()
                if dr_val and not re_date_format.match(dr_val):
                    issues.append(
                        f"Invalid Date Resolved in {filename}: '{dr_val}' "
                        "(expected YYYY-MM-DD)"
                    )
                    ok = False

            # H. Forbidden boilerplate outside code blocks
            in_block = False
            for line_num, line in enumerate(lines, 1):
                stripped = line.strip()
                if stripped.startswith("```"):
                    in_block = not in_block
                    continue
                if in_block:
                    continue
                for bp in FORBIDDEN_BOILERPLATE:
                    if bp in line:
                        issues.append(
                            f"Unmodified template boilerplate in {filename} "
                            f"at line {line_num}: '{bp}'"
                        )
                        ok = False

            # I. Remaining bracket placeholders
            for line_num, placeholder in _find_placeholders(content):
                issues.append(
                    f"Unreplaced placeholder in {filename} "
                    f"at line {line_num}: '[{placeholder}]'"
                )
                ok = False

        except Exception as e:
            issues.append(f"Error reading {filename}: {e}")
            ok = False

    # 3. Report
    if not ok:
        print("❌ POSTMORTEM VALIDATION FAILED")
        print("=" * 60)
        for issue in issues:
            print(f"  • {issue}")
        print("=" * 60)
        print(f"Total issues: {len(issues)}")
        sys.exit(1)
    else:
        print("✅ All postmortems conform to the template and have consistent IDs")
        sys.exit(0)


if __name__ == "__main__":
    main()
