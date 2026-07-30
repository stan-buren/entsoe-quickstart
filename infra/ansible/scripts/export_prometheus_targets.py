#!/usr/bin/env python3
"""Generate Prometheus file_sd targets JSON from SSOT hosts.yml.

Usage:
    uv run python infra/ansible/scripts/export_prometheus_targets.py

Output: JSON array on stdout, written to docker/observability/targets/nodes.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

_project_root = Path(__file__).resolve().parent.parent.parent.parent
sys.path.insert(0, str(_project_root))

from entsoe_pipeline import get_hosts_config  # noqa: E402


def main() -> None:
    hosts = get_hosts_config()
    targets = [
        {"targets": [f"{hosts.hp}:9100"], "labels": {"host": "hp", "role": "workstation"}},
        {"targets": [f"{hosts.asus}:9100"], "labels": {"host": "asus", "role": "compute"}},
        {"targets": [f"{hosts.dell}:9100"], "labels": {"host": "dell", "role": "storage"}},
    ]
    json.dump(targets, sys.stdout, indent=2)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
