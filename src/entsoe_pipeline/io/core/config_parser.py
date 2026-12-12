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

"""Low-level active domains configuration parsing.

Reads the flat domains format defined in ``config/my_entsoe_domains_contract.yml``:

.. code-block:: yaml

    environments:
      PROD:
        Market:
          - EnergyPrices_12.1.D_r3.1
        Load:
          - ActualTotalLoad_6.1.A_r3
        Legacy:
          - R3_Archives
"""

from __future__ import annotations

import logging

from typing import Any

logger = logging.getLogger("entsoe_pipeline.io.core.config_parser")

# Domains under this key map to TP_Legacy_Publications root.
_LEGACY_KEY = "Legacy"


def extract_active_folders(
    env_name: str, config_data: dict[str, Any]
) -> dict[str, Any]:
    """Return ``{folder_name: value}`` for all active folders in *env_name*.

    Handles the flat contract format where each domain key maps directly
    to a list of folder names (or ``true`` for all folders).

    The special domain ``Legacy`` maps to the TP_Legacy_Publications root.
    """
    environments = config_data.get("environments", {})
    env_key = next((k for k in environments if k.upper() == env_name.upper()), None)
    if not env_key:
        return {}

    env_data = environments[env_key]
    active: dict[str, Any] = {}

    for domain, folders in env_data.items():
        if domain == _LEGACY_KEY:
            continue  # handled separately by caller
        if isinstance(folders, list):
            for folder in folders:
                active[folder] = True
        elif folders is True:
            active[domain] = True  # whole domain active
        elif isinstance(folders, dict):
            for folder, val in folders.items():
                if val is not False:
                    active[folder] = val

    return active


def extract_legacy_folders(env_name: str, config_data: dict[str, Any]) -> list[str]:
    """Return legacy folder names for *env_name* from the flat contract."""
    environments = config_data.get("environments", {})
    env_key = next((k for k in environments if k.upper() == env_name.upper()), None)
    if not env_key:
        return []

    env_data = environments[env_key]
    legacy = env_data.get(_LEGACY_KEY, [])
    if isinstance(legacy, list):
        return legacy
    return []
