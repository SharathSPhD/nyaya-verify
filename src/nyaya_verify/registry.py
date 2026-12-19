"""Pack registry: immutable name@version storage, digest pinning, and semantic diff.

Directory layout: <root>/<name>/<version>.yaml plus <root>/<name>/index.json (version -> sha256).
A deployment pins `name@version#digest8`; loading fails if the file no longer matches the pin, so a
silently edited policy cannot be verified against (model-risk requirement).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import yaml

from .audit import digest
from .core.pack import DomainPack
from .packtools import has_errors, lint_pack

_VER = re.compile(r"^\d+(\.\d+){0,2}$")


def _key(v: str):
    return tuple(int(x) for x in v.split("."))


class PackRegistry:
    def __init__(self, root: str | Path):
        self.root = Path(root)

    def _idx(self, name: str) -> dict:
        p = self.root / name / "index.json"
        return json.loads(p.read_text()) if p.exists() else {}

    def publish(self, pack_path: str | Path, version: str, force_lint: bool = False) -> str:
        if not _VER.match(version):
            raise ValueError(f"bad version {version!r}; use 1, 1.2 or 1.2.3")
        pack = DomainPack.from_yaml(pack_path)
        issues = lint_pack(pack)
        if has_errors(issues) and not force_lint:
            raise ValueError("pack has lint errors: " + "; ".join(str(i) for i in issues
                                                                    if i.level == "error"))
        idx = self._idx(pack.name)
        if version in idx:
            raise ValueError(f"{pack.name}@{version} already published; versions are immutable")
        d = digest(pack.model_dump(mode="json"))
        dest = self.root / pack.name
        dest.mkdir(parents=True, exist_ok=True)
        (dest / f"{version}.yaml").write_text(Path(pack_path).read_text())
        idx[version] = d
        (dest / "index.json").write_text(json.dumps(idx, indent=1, sort_keys=True))
        return d

    def versions(self, name: str) -> list[str]:
        return sorted(self._idx(name), key=_key)

    def load(self, ref: str) -> DomainPack:
        """ref = name | name@version | name@version#digestprefix (no version = latest)."""
        name, _, rest = ref.partition("@")
        ver, _, pin = rest.partition("#")
        vs = self.versions(name)
        if not vs:
            raise KeyError(f"no pack {name!r} in registry {self.root}")
        ver = ver or vs[-1]
        if ver not in vs:
            raise KeyError(f"{name}@{ver} not found; have {vs}")
        pack = DomainPack.from_yaml(self.root / name / f"{ver}.yaml")
        d = digest(pack.model_dump(mode="json"))
        if d != self._idx(name)[ver]:
            raise ValueError(f"{name}@{ver} content does not match its published digest (tampered)")
        if pin and not d.startswith(pin):
            raise ValueError(f"{name}@{ver} digest {d[:8]} does not match pin {pin}")
        return pack


def diff_packs(old: DomainPack, new: DomainPack) -> dict:
    """What a policy change does: rules added/removed/changed, per (id, version)."""
    o = {(r.id, r.version): r for r in old.rules}
    n = {(r.id, r.version): r for r in new.rules}
    changed = [f"{k[0]} v{k[1]}" for k in o.keys() & n.keys()
               if o[k].model_dump(mode="json") != n[k].model_dump(mode="json")]
    return {"added": sorted(f"{k[0]} v{k[1]}" for k in n.keys() - o.keys()),
            "removed": sorted(f"{k[0]} v{k[1]}" for k in o.keys() - n.keys()),
            "changed": sorted(changed),
            "decisions_changed": old.decisions != new.decisions,
            "predicates_changed": old.predicates != new.predicates,
            "absence_changed": ({k: v.model_dump() for k, v in old.absence_requirements.items()}
                                != {k: v.model_dump() for k, v in new.absence_requirements.items()})}


def diff_yaml(a: str | Path, b: str | Path) -> dict:
    return diff_packs(DomainPack.model_validate(yaml.safe_load(Path(a).read_text())),
                      DomainPack.model_validate(yaml.safe_load(Path(b).read_text())))
