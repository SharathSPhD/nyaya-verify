"""Built-in packs (screening, AML, fraud) resolvable by name, from the wheel or a source checkout."""
from __future__ import annotations

from pathlib import Path

from .core.pack import DomainPack

_CANDIDATES = [Path(__file__).parent / "domains" / "packs",
               Path(__file__).parents[2] / "configs" / "packs"]


def builtin_names() -> list[str]:
    for d in _CANDIDATES:
        if d.is_dir() and any(d.glob("*.yaml")):
            return sorted(p.stem for p in d.glob("*.yaml") if not p.stem.endswith(".examples"))
    return []


def load_builtin(name: str) -> DomainPack:
    for d in _CANDIDATES:
        p = d / f"{name}.yaml"
        if p.exists():
            return DomainPack.from_yaml(p)
    raise KeyError(f"no built-in pack {name!r}; available: {builtin_names()}")
