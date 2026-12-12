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

"""Parse ADR, Postmortem, and RCA documents into structured data for the docs browser."""

from __future__ import annotations

import os
import re

from pathlib import Path
from typing import Any

import markdown

DOCS_ROOT = Path(os.environ.get("DOCS_DIR", Path(__file__).resolve().parent / "docs"))

DOC_TYPES = {
    "adr": {"dir": "adr", "prefix": "ADR-", "label": "ADR"},
    "postmortem": {"dir": "postmortem", "prefix": "PM-", "label": "Postmortem"},
    "rca": {"dir": "rca", "prefix": "RCA-", "label": "RCA"},
}

_METADATA_RE = re.compile(r"^\*\*(.+?)\*\*\s*(.*)")
_TITLE_RE = re.compile(r"^#\s+(?:ADR|PM|RCA)-\d+\s*:?\s*(.+)", re.IGNORECASE)


def _parse_metadata(lines: list[str]) -> tuple[dict[str, str], int]:
    """Extract metadata key-value pairs from the document.

    Scans for a `## Metadata` heading, then parses `**Key:** Value` lines
    under it until the next heading or blank line gap.

    Returns (metadata_dict, index_of_body_start).
    """
    meta: dict[str, str] = {}
    body_start = 0
    in_meta = False

    for i, line in enumerate(lines):
        stripped = line.strip()

        # Detect "## Metadata" section start
        if stripped.lower().startswith("## metadata"):
            in_meta = True
            continue

        # End metadata on next heading
        if in_meta and stripped.startswith("##"):
            body_start = i
            break

        if in_meta:
            m = _METADATA_RE.match(stripped)
            if m:
                key = m.group(1).strip().rstrip(":").lower()
                val = m.group(2).strip()
                if val:
                    meta[key] = val
            elif stripped == "---":
                # horizontal rule — end of metadata block
                body_start = i + 1
                break

    if body_start == 0:
        # Fallback: body starts after metadata block or at line 0
        body_start = i + 1 if in_meta else 0

    return meta, body_start


def _extract_date(meta: dict[str, str]) -> str:
    """Extract a date string from various metadata key formats across doc types."""
    for key in ("date", "incident date", "date of incident", "version/date"):
        raw = meta.get(key, "")
        if raw:
            # ADR format: "v1.0 / 2026-05-19" → extract date part
            if "/" in raw and not raw.strip().startswith("20"):
                parts = raw.rsplit("/", 1)
                raw = parts[1].strip() if len(parts) == 2 else raw
            # Take first token if there's a space (e.g., "2026-08-05 03:00 MSK")
            return raw.split()[0] if raw else ""
    return ""


def _parse_one(
    filepath: Path, doc_type: str, cfg: dict[str, str]
) -> dict[str, Any] | None:
    """Parse a single document file. Returns None if unparseable."""
    try:
        text = filepath.read_text(encoding="utf-8")
    except Exception:
        return None

    lines = text.splitlines()
    if not lines:
        return None

    # Extract title from first heading line
    title_match = _TITLE_RE.match(lines[0].strip())
    title = title_match.group(1).strip() if title_match else filepath.stem

    # Extract ID from filename
    id_match = re.match(rf"{cfg['prefix']}(\d{{3,4}})", filepath.stem)
    doc_id = f"{cfg['prefix']}{id_match.group(1)}" if id_match else filepath.stem

    # Extract metadata and find where body starts
    meta, body_start = _parse_metadata(lines)

    # Body: everything after metadata block, skip empty separator lines
    body_lines = lines[body_start:]
    while body_lines and not body_lines[0].strip():
        body_lines.pop(0)

    # Convert markdown body to HTML, handling mermaid blocks
    md_body = "\n".join(body_lines)
    html = markdown.markdown(
        md_body, extensions=["tables", "fenced_code", "codehilite"]
    )
    # Convert mermaid code blocks to Mermaid-compatible divs
    html = re.sub(
        r"<pre><code class=\"language-mermaid\">(.*?)</code></pre>",
        r'<div class="mermaid">\1</div>',
        html,
        flags=re.DOTALL,
    )

    return {
        "type": cfg["label"],
        "id": doc_id,
        "title": title,
        "file": filepath.name,
        "status": meta.get("status", ""),
        "date": _extract_date(meta),
        "severity": meta.get("severity", ""),
        "author": meta.get("author", ""),
        "duration": meta.get("duration", ""),
        "impact": meta.get("impact", ""),
        "metadata": meta,
        "html": html,
    }


def load_all_docs(docs_root: Path | None = None) -> list[dict[str, Any]]:
    """Walk docs/ and parse all ADR, Postmortem, and RCA files.

    Args:
        docs_root: Root docs directory. Defaults to DOCS_ROOT.

    Returns:
        List of document dicts sorted by type then ID.
    """
    root = docs_root or DOCS_ROOT
    if not root.exists():
        return []

    docs: list[dict[str, Any]] = []

    for key, cfg in DOC_TYPES.items():
        type_dir = root / cfg["dir"]
        if not type_dir.is_dir():
            continue

        for f in sorted(type_dir.iterdir()):
            if not f.name.endswith(".md"):
                continue
            if "template" in f.parts:
                continue
            if not f.name.startswith(cfg["prefix"]):
                continue

            parsed = _parse_one(f, key, cfg)
            if parsed:
                docs.append(parsed)

    # Sort by type order then by ID
    type_order = {"ADR": 0, "Postmortem": 1, "RCA": 2}
    docs.sort(key=lambda d: (type_order.get(d["type"], 99), d["id"]))

    return docs
