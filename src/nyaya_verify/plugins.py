"""Plugin discovery (entry points) for the verifier platform.

A third-party package extends the platform without touching this repo by declaring entry points:

    [project.entry-points."nyaya_verify.adapters"]      # agent output -> Argument
    my-framework = "my_pkg.adapter:MyAdapter"           # class with .name and .to_argument()
    [project.entry-points."nyaya_verify.detectors"]     # extra fault detector
    my-check = "my_pkg.detect:MyDetector"               # class with .name and .detect(ctx)
    [project.entry-points."nyaya_verify.packs"]         # a whole domain
    kyb = "my_pkg.packs:load_kyb"                       # callable -> DomainPack (or a YAML path)
    [project.entry-points."nyaya_verify.datasets"]      # data connector yielding LabeledCase items
    synthetic = "fincrime_data:Connector"               # class/factory with .name and .cases()
    [project.entry-points."nyaya_verify.sinks"]         # where verifications go (SIEM, queue, case system)
    siem = "my_pkg.sinks:make_sink"                     # callable -> fn(Verification)

Contract: `PLUGIN_API` is the integer plugin API version. A plugin may declare `api_version`; a plugin
that needs a newer API than this platform provides is skipped with a recorded error. A plugin that
fails to import or register never breaks the platform; failures are reported in `PluginReport.errors`.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from importlib.metadata import entry_points
from pathlib import Path
from typing import Any

PLUGIN_API = 1
GROUPS = ("nyaya_verify.adapters", "nyaya_verify.detectors", "nyaya_verify.packs",
          "nyaya_verify.sinks", "nyaya_verify.datasets")


@dataclass
class PluginError:
    group: str
    name: str
    error: str


@dataclass
class PluginReport:
    loaded: list[str] = field(default_factory=list)
    errors: list[PluginError] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"plugin_api": PLUGIN_API, "loaded": self.loaded,
                "errors": [e.__dict__ for e in self.errors]}


def discover(groups: tuple[str, ...] = GROUPS) -> list[Any]:
    """Entry points advertised by installed packages, for the given groups."""
    out: list[Any] = []
    for g in groups:
        out.extend(entry_points(group=g))
    return out


def _check_api(obj: Any) -> None:
    need = getattr(obj, "api_version", PLUGIN_API)
    if need > PLUGIN_API:
        raise RuntimeError(f"plugin needs plugin API {need}, platform provides {PLUGIN_API}")


def load_plugins(nyaya, entry_points: list[Any] | None = None) -> PluginReport:
    """Register every discovered plugin into `nyaya` (and the global adapter/detector registries)."""
    from .adapters.base import register_adapter
    from .core.detectors.base import register as register_detector

    rep = PluginReport()
    for ep in (discover() if entry_points is None else entry_points):
        key = f"{ep.group}:{ep.name}"
        try:
            obj = ep.load()
            _check_api(obj)
            if ep.group == "nyaya_verify.adapters":
                if not getattr(obj, "name", None):
                    obj.name = ep.name
                register_adapter(obj)
            elif ep.group == "nyaya_verify.detectors":
                if not getattr(obj, "name", None):
                    obj.name = ep.name
                register_detector(obj)
            elif ep.group == "nyaya_verify.packs":
                pack = obj() if callable(obj) else obj
                nyaya.register(ep.name, pack if not isinstance(pack, Path) else str(pack))
            elif ep.group == "nyaya_verify.datasets":
                nyaya.register_dataset(obj() if isinstance(obj, type) or callable(obj) else obj)
            elif ep.group == "nyaya_verify.sinks":
                nyaya.on_verification(obj())
            else:
                raise ValueError(f"unknown plugin group {ep.group}")
            rep.loaded.append(key)
        except Exception as e:  # noqa: BLE001 - isolate third-party failures
            rep.errors.append(PluginError(ep.group, ep.name, f"{type(e).__name__}: {e}"))
    return rep
