"""Built-in packs (screening, AML, fraud) resolvable by name, from the wheel or a source checkout."""
from __future__ import annotations

from pathlib import Path

from .core.pack import DomainPack

_CANDIDATES = [Path(__file__).parent / "domains" / "packs",
               Path(__file__).parents[2] / "configs" / "packs"]


# What a caller can select without the operator doing anything. Every other built-in pack is opt-in: the domain is named
# in each request (by the agent itself over MCP), so registering a looser pack would let the caller choose it (issue 655).
DEFAULT_PACKS = ("aml", "fraud", "screening")


def builtin_names() -> list[str]:
    for d in _CANDIDATES:
        if d.is_dir() and any(d.glob("*.yaml")):
            return sorted(p.stem for p in d.glob("*.yaml") if not p.stem.endswith(".examples"))
    return []


def pack_path(name: str) -> Path:
    for d in _CANDIDATES:
        p = d / f"{name}.yaml"
        if p.exists():
            return p
    raise KeyError(f"no built-in pack {name!r}; available: {builtin_names()}")


def load_builtin(name: str) -> DomainPack:
    return DomainPack.from_yaml(pack_path(name))


_FEATURE_CANDIDATES = [Path(__file__).parent / "domains" / "features.yaml",
                       Path(__file__).parents[2] / "configs" / "features.yaml"]


def builtin_features():
    """The shared feature catalogue, from the wheel or a source checkout."""
    from .features.store import FeatureStore
    for p in _FEATURE_CANDIDATES:
        if p.exists():
            return FeatureStore.from_yaml(p)
    raise FileNotFoundError("features.yaml not found")
