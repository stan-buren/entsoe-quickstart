#!/usr/bin/env python3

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
        {
            "targets": [f"{hosts.hp}:9100"],
            "labels": {"host": "hp", "role": "workstation"},
        },
        {
            "targets": [f"{hosts.asus}:9100"],
            "labels": {"host": "asus", "role": "compute"},
        },
        {
            "targets": [f"{hosts.dell}:9100"],
            "labels": {"host": "dell", "role": "storage"},
        },
    ]
    json.dump(targets, sys.stdout, indent=2)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
