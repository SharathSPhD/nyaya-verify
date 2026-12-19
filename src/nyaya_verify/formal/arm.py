"""Run the formal arm: write items as AnTT modules, check them in batches, read the verdict per theorem."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path

import yaml
from pydantic import BaseModel, Field

from ..core.model import Argument, Case
from ..core.pack import DomainPack
from .emit import emit_item

CONFIG = Path(__file__).parents[3] / "configs" / "formal.yaml"


DEFAULT_AUDITS = {
    "ashraya_asiddha": "c_ashraya", "svarupa_asiddha": "c_svarupa", "kalatita": "c_kalatita",
    "badhita": "c_badhita", "viruddha": "c_viruddha", "vyapyatva_asiddha": "c_vyapyatva",
    "savyabhichara": "c_savyabhichara", "satpratipaksha": "c_satpratipaksha",
    "anupalabdhi": "c_anupalabdhi", "paksabhasa": "c_paksabhasa"}


class FormalConfig(BaseModel):
    antt_bin: str = ""
    antt_lib: str = ""
    cache_dir: str = ""
    jobs: int = 4
    chunk: int = 150
    step_limit: int = 2_000_000
    audits: dict[str, str] = Field(default_factory=dict)


def load_config(path: str | Path | None = None, **override) -> FormalConfig:
    cfg_path = Path(path or CONFIG)
    if not cfg_path.exists():          # installed wheel: no configs/ folder, use the shipped defaults
        return FormalConfig(audits=dict(DEFAULT_AUDITS), antt_bin=os.environ.get("ANTT_BIN", ""),
                            antt_lib=os.environ.get("ANTT_LIB", ""), **override)
    raw = cfg_path.read_text()
    raw = re.sub(r"\$\{(\w+)\}", lambda m: os.environ.get(m.group(1), ""), raw)
    data = {k: v for k, v in (yaml.safe_load(raw) or {}).items() if v is not None}
    data.update(override)
    return FormalConfig.model_validate(data)


@dataclass
class Verdict:
    failed: set[str] = field(default_factory=set)   # audits whose theorem the kernel refused
    error: str = ""                                  # parse/limit/internal error: no verdict
    module_sha: str = ""                             # sha256 of the emitted AnTT module (the statement checked)
    checked: int = 0                                 # theorems the kernel accepted

    @property
    def flagged(self) -> bool:
        return bool(self.failed)


@dataclass
class BatchStats:
    items: int = 0
    seconds: float = 0.0


class AnttArm:
    """`check_many` is the batch interface; `__call__` is the (case, argument, pack) -> flagged baseline form."""

    def __init__(self, cfg: FormalConfig | None = None):
        self.cfg = cfg or load_config()
        self.stats = BatchStats()
        self.kernel_build = ""
        if not self.cfg.antt_bin or not Path(self.cfg.antt_bin).exists():
            raise FileNotFoundError("antt binary not found: set ANTT_BIN (see configs/formal.yaml)")
        if not self.cfg.antt_lib or not Path(self.cfg.antt_lib).is_dir():
            raise FileNotFoundError("antt library not found: set ANTT_LIB to antt/lib")

    # --- project -----------------------------------------------------------------------------
    def _project(self, root: Path, modules: dict[str, str]) -> None:
        src = root / "src"
        src.mkdir(parents=True)
        lib = Path(self.cfg.antt_lib)
        (root / "antt-project.json").write_text(json.dumps({
            "name": "nyaya_formal", "src": "src", "native-extensions": ["nat"],
            "mounts": {"std": str(lib), "native": str(lib / "native")}}))
        prelude = resources.files("nyaya_verify.formal").joinpath("antt/Nyaya.antt").read_text()
        (src / "Nyaya.antt").write_text(prelude)
        (src / "Lib.antt").write_text("mod Nyaya\n" + "".join(f"mod {n}\n" for n in modules))
        for n, text in modules.items():
            (src / f"{n}.antt").write_text(text)

    def check_many(self, items: list[tuple]) -> dict[str, Verdict]:
        out: dict[str, Verdict] = {}
        for i in range(0, len(items), self.cfg.chunk):
            out.update(self._check_chunk(items[i:i + self.cfg.chunk]))
        return out

    def _check_chunk(self, items) -> dict[str, Verdict]:
        mods = {f"Item{n}": emit_item(c, a, p, self.cfg.audits, rest[0] if rest else None,
                          rest[1] if len(rest) > 1 else None)
                for n, (_, c, a, p, *rest) in enumerate(items)}
        keys = {f"Item{n}": k for n, (k, *_rest) in enumerate(items)}
        tmp = Path(tempfile.mkdtemp(prefix="nyaya-formal-"))
        try:
            self._project(tmp, mods)
            env = dict(os.environ)
            env["ANTT_CACHE_DIR"] = self.cfg.cache_dir or str(tmp / "cache")
            t0 = time.time()
            proc = subprocess.run(
                [self.cfg.antt_bin, "report", "-j", str(self.cfg.jobs), "--step-limit", str(self.cfg.step_limit),
                 str(tmp)], capture_output=True, text=True, env=env, timeout=3600, check=False)
            self.stats.seconds += time.time() - t0
            self.stats.items += len(items)
            return self._parse(proc, mods, keys)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def _parse(self, proc, mods, keys) -> dict[str, Verdict]:
        res = {keys[m]: Verdict(module_sha=hashlib.sha256(mods[m].encode()).hexdigest()) for m in mods}
        try:
            doc = json.loads(proc.stdout)
        except json.JSONDecodeError:
            for v in res.values():
                v.error = (proc.stderr or proc.stdout)[-300:] or f"exit {proc.returncode}"
            return res
        self.kernel_build = (doc.get("antt") or {}).get("kernel_build", self.kernel_build)
        audit_of = {f"thm_{c}": c for c in self.cfg.audits} | {"thm_history": "history"}
        for m in doc.get("modules", []):
            if m.get("library") != "nyaya_formal":
                continue
            mod = str(m.get("name", "")).split(".")[-1]
            if mod == "Nyaya" and not str(m.get("verdict", "")).startswith("accepted"):
                raise RuntimeError("the AnTT prelude (Nyaya.antt) was not accepted by antt: " + str(m.get("verdict")))
            key = keys.get(mod)
            if key is None:
                continue
            bad = [d for d in m.get("declaration_reports", []) if d.get("status") != "admitted"]
            res[key].checked = int((m.get("counts") or {}).get("admitted", 0))
            for d in bad:
                if d.get("depends_on_unadmitted"):
                    res[key].error = res[key].error or f"{d.get('name')}: depends on a rejected declaration"
                elif d.get("name") in audit_of:
                    res[key].failed.add(audit_of[d["name"]])
                else:
                    res[key].error = res[key].error or f"{d.get('name')}: {d.get('status')}"
            if not bad and not str(m.get("verdict", "")).startswith("accepted"):
                res[key].error = res[key].error or str(m.get("verdict"))
        return res

    def __call__(self, case: Case, arg: Argument, pack: DomainPack) -> bool:
        return self.check_many([("x", case, arg, pack)])["x"].flagged
