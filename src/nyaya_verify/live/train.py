"""Train the live ML tier on a *different seed* of the same arena, so the in-loop features have the same distribution
(30-day bank-local window) and the evaluation world is held out. Labels are the twin's ground truth for 'account is party
to a laundering transaction in the window'; the model never sees account ids."""
from __future__ import annotations

from pathlib import Path

from fintwin.release import build, config_for

from ..regtech.ml import MLTier, split
from .arena import Arena, LiveConfig


def collect(seed: int, size: str, **over) -> tuple[list[dict], list[int]]:
    w = build(config_for(size, seed, **over))
    a = Arena(w, LiveConfig(seed=seed, size=size, tiers=("rules",), observe_only=True, collect_rows=True,
                            screening=False, fraud=False, adaptive_crime=False)).run()
    rows, labels = zip(*a.rows)
    return list(rows), list(labels)


def train_ml(train_seed: int = 11, size: str = "small", kind: str = "gbt", heldout_seed: int | None = 13, out: str | Path | None = None):
    rows, y = collect(train_seed, size)
    a, b, c, d = split(rows, y, 0.2, 0)
    tier = MLTier.train(a, b, kind=kind)
    rep = {"train_seed": train_seed, "kind": kind, "n": len(rows), "pos": sum(y), "internal_val": tier.evaluate(c, d)}
    if heldout_seed is not None:
        hr, hy = collect(heldout_seed, size)
        rep["heldout_seed"] = heldout_seed
        rep["heldout"] = {**tier.evaluate(hr, hy), "pos_rate": round(sum(hy) / len(hy), 4)}
    tier.meta |= {"train_seed": train_seed, "size": size}
    if out:
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        tier.save(out)
    return tier, rep
