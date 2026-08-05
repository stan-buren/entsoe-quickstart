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

"""Validate RCA filename, title consistency, structure, and placeholders.

This pre-commit hook enforces structural and content validation for Root Cause
Analysis documents. It checks naming conventions, required headings, severity
levels, status values, minimum 5 Whys levels in the main causal chain, the
"therefore" test in the Summary section, and unreplaced template boilerplate —
mirroring the ADR and postmortem validators.
"""

import re
import sys

from pathlib import Path

from entsoe_pipeline import RCA_DIR, RCA_TEMPLATE_PATH

# ── Configuration ──────────────────────────────────────────────────────────
ROOT_DIR = Path(sys.argv[1]) if len(sys.argv) > 1 else RCA_DIR
TEMPLATE_PATH = RCA_TEMPLATE_PATH

FORBIDDEN_BOILERPLATE = [
    "[Critical | Major | Minor]",
    "[Draft | In Review | Approved | Superseded]",
    "YYYY-MM-DD",
    "[e.g.,",
    "[One sentence",
    "[Exact, measurable",
    "[Answer.",
    "[Normal operation",
    "[First anomaly",
    "[Key takeaway]",
    "[Process change",
    "[Action description]",
]

VALID_SEVERITIES = {"Critical", "Major", "Minor"}
VALID_STATUSES = {"Draft", "In Review", "Approved", "Superseded"}


# ── Helpers ────────────────────────────────────────────────────────────────


def _get_template_headings(template_file: Path) -> list[str]:
    """Extract second-level headings from the RCA template."""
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
            if stripped.startswith("## "):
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
        # Skip headings (they contain instructional text in brackets)
        if stripped.startswith("#"):
            continue
        for match in pattern.finditer(line):
            text = match.group(1).strip()
            if not text or text.lower() in {"x", "/"}:
                continue
            if re.match(r"^RCA-\d{3,4}$", text, re.IGNORECASE):
                continue
            # Skip known SQL error codes and identifiers
            if re.match(r"^[A-Z_]+$", text):
                continue
            # Skip checkbox items like "- [ ] description"
            if re.match(r"^- \[[\sxX]\]", line.strip()):
                continue
            placeholders.append((line_num, text))
    return placeholders


def _count_why_levels(content: str) -> int:
    """Count distinct Why #N headings in the Five Whys section."""
    fw_match = re.search(
        r"^##\s+Five Whys\s*\n(.*?)(?=^##\s|\Z)", content, re.DOTALL | re.MULTILINE
    )
    if not fw_match:
        return 0
    fw_text = fw_match.group(1)
    why_numbers = set()
    for m in re.finditer(r"^###\s+Why\s+#(\d+):", fw_text, re.MULTILINE):
        why_numbers.add(int(m.group(1)))
    return len(why_numbers)


def _has_therefore_chain(content: str) -> bool:
    """Check Summary section contains the therefore arrow chain."""
    summary = re.search(
        r"^##\s+Summary\s*\n(.*?)(?=^##\s|\Z)", content, re.DOTALL | re.MULTILINE
    )
    if not summary:
        return False
    return bool(re.search(r"↓\s*therefore", summary.group(1), re.IGNORECASE))


def _has_action_categories(content: str) -> set[str]:
    """Return the set of action item categories found."""
    return {
        m.group(1)
        for m in re.finditer(
            r"^###\s+(Immediate|Short-Term|Long-Term)", content, re.MULTILINE
        )
    }


# ── Main ───────────────────────────────────────────────────────────────────


def main() -> None:
    """Validate all RCA markdown files against the template."""
    # 1. Path checks
    if not ROOT_DIR.exists():
        print(f"RCA directory not found: {ROOT_DIR}")
        sys.exit(1)

    if not TEMPLATE_PATH.exists():
        print(f"RCA template not found: {TEMPLATE_PATH}")
        sys.exit(1)

    required_headings = _get_template_headings(TEMPLATE_PATH)

    ok = True
    issues: list[str] = []

    re_filename = re.compile(r"RCA-(\d{3,4})-.*\.md$")
    re_title = re.compile(r"#\s*RCA[-\s]?0*(\d+)\s*:?", re.IGNORECASE)
    re_severity_meta = re.compile(r"\*\*Severity:\*\*\s*(.*)")
    re_status_meta = re.compile(r"\*\*Status:\*\*\s*(.*)")
    re_date_meta = re.compile(r"\*\*Date:\*\*\s*(.*)")
    re_incident_date_meta = re.compile(r"\*\*Incident Date:\*\*\s*(.*)")
    re_date_simple = re.compile(r"^\d{4}-\d{2}-\d{2}$")

    # 2. Iterate RCA files
    for file_path in sorted(ROOT_DIR.iterdir()):
        if not file_path.name.lower().endswith(".md"):
            continue
        if file_path.is_dir():
            continue

        filename = file_path.name

        # A. Filename: RCA-XXX-title-slug.md
        m = re_filename.match(filename)
        if not m:
            issues.append(
                f"Bad filename format: {filename} (expected RCA-XXX-slug.md)"
            )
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
                    f"No RCA ID in title of {filename}: '{first_line}'"
                )
                ok = False
                continue

            title_id = f"{int(m2.group(1)):04d}"
            if file_id != title_id:
                issues.append(
                    f"ID mismatch in {filename}: "
                    f"filename has RCA-{file_id} but title has RCA-{title_id}"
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
                if stripped.startswith("## "):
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

            # F. Date (required, simple YYYY-MM-DD)
            date_match = re_date_meta.search(content)
            if date_match:
                date_val = date_match.group(1).strip()
                if not re_date_simple.match(date_val):
                    issues.append(
                        f"Invalid Date in {filename}: '{date_val}' "
                        "(expected YYYY-MM-DD)"
                    )
                    ok = False
            else:
                issues.append(f"Missing Date in {filename}")
                ok = False

            # G. Incident Date (must contain at minimum YYYY-MM-DD)
            id_match = re_incident_date_meta.search(content)
            if id_match:
                id_val = id_match.group(1).strip()
                date_part = id_val.split()[0] if " " in id_val else id_val
                if not re_date_simple.match(date_part):
                    issues.append(
                        f"Invalid Incident Date in {filename}: '{id_val}' "
                        "(expected YYYY-MM-DD or YYYY-MM-DD HH:MM TZ)"
                    )
                    ok = False
            else:
                issues.append(f"Missing Incident Date in {filename}")
                ok = False

            # H. Five Whys — minimum 5 levels
            why_count = _count_why_levels(content)
            if why_count < 5:
                issues.append(
                    f"Five Whys section in {filename} has only {why_count} "
                    "Why level(s); minimum 5 required"
                )
                ok = False

            # I. Summary — therefore chain
            if not _has_therefore_chain(content):
                issues.append(
                    f"Summary section in {filename} missing '↓ therefore' chain"
                )
                ok = False

            # J. Action items — all three categories required
            categories = _has_action_categories(content)
            missing_cats = {"Immediate", "Short-Term", "Long-Term"} - categories
            if missing_cats:
                issues.append(
                    f"Missing action item categories in {filename}: "
                    f"{', '.join(sorted(missing_cats))}"
                )
                ok = False

            # K. Forbidden boilerplate outside code blocks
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

            # L. Remaining bracket placeholders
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
        print("❌ RCA VALIDATION FAILED")
        print("=" * 60)
        for issue in issues:
            print(f"  • {issue}")
        print("=" * 60)
        print(f"Total issues: {len(issues)}")
        sys.exit(1)
    else:
        print("✅ All RCAs conform to the template and have consistent IDs")
        sys.exit(0)


if __name__ == "__main__":
    main()
