"""Dataset connector for the ABM digital twin (`twin/`, package `fintwin`), an independent app with its own API.

The twin emits finsynth-schema releases (see dataset/docs/ABM_CONTRACT.md), so this connector is a thin
transport on top of `FinsynthDataset`: it can read a release directory, or pull one from a running twin over
its REST API (stdlib urllib, no dependency on the fintwin package).

    ds = FintwinDataset(url="http://localhost:8800", run="run-small-7")     # or NYAYA_FINTWIN_URL
    for lc in ds.cases("aml"): ...        # includes twin-only typologies (shell_layering, mule_app_scam, ...)

`vet()` reports, per typology, how often the built-in packs can justify the dataset's gold decision, which is the
signal the twin and the verifier research threads use to file `gap` issues.
"""
from __future__ import annotations

import json
import os
import tempfile
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

from ..builtin import load_builtin
from ..synth.gold import build_gold
from .finsynth import FinsynthDataset


def _http(url: str, key: str | None, timeout: int = 120) -> bytes:
    req = urllib.request.Request(url, headers={"X-API-Key": key} if key else {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def fetch_release(url: str, run: str | None = None, api_key: str | None = None, dest: str | Path | None = None) -> Path:
    """Download a twin release (manifest + files) to `dest` and return the directory."""
    base = url.rstrip("/")
    q = f"?run={run}" if run else ""
    manifest = json.loads(_http(f"{base}/v1/release/manifest{q}", api_key))
    out = Path(dest) if dest else Path(tempfile.mkdtemp(prefix="fintwin-"))
    for rel in manifest["files"]:
        f = out / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(_http(f"{base}/v1/release/files/{rel}{q}", api_key))
    (out / "MANIFEST.json").write_text(json.dumps(manifest))
    return out


class FintwinDataset(FinsynthDataset):
    name = "fintwin"

    def __init__(self, root: str | Path | None = None, url: str | None = None, run: str | None = None,
                 api_key: str | None = None):
        url = url or os.environ.get("NYAYA_FINTWIN_URL")
        if root is None and url:
            root = fetch_release(url, run, api_key or os.environ.get("NYAYA_FINTWIN_KEY"))
        root = root or os.environ.get("NYAYA_FINTWIN_DIR")
        if not root:
            raise ValueError("FintwinDataset needs root=, url= (a running twin) or NYAYA_FINTWIN_DIR / NYAYA_FINTWIN_URL")
        super().__init__(root)

    def cases(self, domain=None, limit=None):
        for lc in super().cases(domain, limit):
            lc.case.meta["source"] = "abm-twin"
            yield lc


def vet(ds: FintwinDataset | None = None) -> dict:
    """Coverage of the twin's gold labels by the built-in packs, per domain and typology/variant."""
    ds = ds or FintwinDataset()
    out: dict = {"dataset_root": str(ds.root), "coverage": {}}
    for d in ("screening", "aml", "fraud"):
        pack = load_builtin(d)
        seg: dict[str, Counter] = defaultdict(Counter)
        for lc in ds.cases(d):
            g = build_gold(lc.case, pack)
            s = lc.meta.get("typology") or lc.meta.get("variant") or lc.meta.get("kind")
            k = "undecidable" if g is None else ("agrees" if g.pratijna.value == lc.gold["predicate_value"] else "disagrees")
            seg[f'{s}{"" if lc.meta.get("kind") in (None, "laundering") else "*"}'][k] += 1
        out["coverage"][d] = {k: dict(v) for k, v in sorted(seg.items())}
    return out
