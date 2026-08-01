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

"""Generates the active domains configuration checklist from user-editable template."""

from __future__ import annotations

import yaml

from entsoe_pipeline.config.paths import (
    MY_ENTSOE_DOMAINS_CONFIG_DIR,
    MY_ENTSOE_DOMAINS_YML,
    OVERVIEW_YML,
)
from entsoe_pipeline.fms_metadata.core import build_domains_checklist


def generate_my_entsoe_domains() -> None:
    """Loads the user-editable domains template and writes the active checklist.

    Reads ``config/my_entsoe_domains/domains.yml`` as the user template. If the
    template already contains a full ``environments`` structure it is used as-is.
    Otherwise, ``fms_metadata/overview.yml`` is loaded for dynamic expansion
    via :func:`build_domains_checklist`. The result is saved to
    ``.data/my_entsoe_domains.yml``.

    Raises:
        FileNotFoundError: If the template or overview file is missing.
        ValueError: If the template format is unrecognized.
    """
    domains_yml = MY_ENTSOE_DOMAINS_CONFIG_DIR / "domains.yml"

    if not domains_yml.exists():
        raise FileNotFoundError(
            f"Domains configuration template not found at: {domains_yml}"
        )

    with domains_yml.open(encoding="utf-8") as f:
        template_data = yaml.safe_load(f) or {}

    overview_data = None
    if "environments" not in template_data:
        if not OVERVIEW_YML.exists():
            raise FileNotFoundError(
                f"Overview catalog not found at: {OVERVIEW_YML}. "
                "Please run overview_ingest first."
            )
        with OVERVIEW_YML.open(encoding="utf-8") as f:
            overview_data = yaml.safe_load(f) or {}

    transformed = build_domains_checklist(template_data, overview_data)

    from entsoe_pipeline.logger.yml_observability import save_yaml_with_observability

    save_yaml_with_observability(
        MY_ENTSOE_DOMAINS_YML,
        transformed,
        is_my_entsoe_domains=True,
    )


if __name__ == "__main__":
    generate_my_entsoe_domains()
