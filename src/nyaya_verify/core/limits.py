"""Settings the policy facts and the monitoring software must agree on."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml

_CATALOGUES = [Path(__file__).parents[1] / "domains" / "features.yaml",          # installed wheel
               Path(__file__).parents[3] / "configs" / "features.yaml"]          # source checkout


@lru_cache(maxsize=1)
def near_limit_band() -> float:
    """How close under a reporting limit counts as "just under"; set as `near_limit_band` in the feature catalogue."""
    for p in _CATALOGUES:
        if p.exists():
            return float(yaml.safe_load(p.read_text())["near_limit_band"])
    raise FileNotFoundError("features.yaml not found")
