"""One-factor sensitivity of the live arena to its author-written assumptions (review issue #128).

Arm rules+ml (scripted agent), static vs adaptive crime, mean over seeds. The question: is the
~0.02 adaptive interdiction a floor set by these constants?   python scripts/live_ablation.py --seeds 7 8 9
"""
from __future__ import annotations

import argparse
import json
import statistics as st
from pathlib import Path

from fintwin.release import build, config_for

from nyaya_verify.live.run import run_one
from nyaya_verify.regtech.ml import MLTier

GRID = {
    "mlro_capacity": [4, 12, 48, 400],
    "exit_delay_days": [0, 2, 7, 30],
    "org_eps": [0.0, 0.15, 0.5],
    "org_lr": [0.1, 0.3, 0.9],
    "review_every": [1, 3, 7],
    "on_sar": ["exit", "monitor"],
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", default="small")
    ap.add_argument("--seeds", type=int, nargs="+", default=[7, 8, 9])
    ap.add_argument("--ml-load", required=True)
    ap.add_argument("--arm", default="rules+ml")
    ap.add_argument("--out", default="results/live/ablation.json")
    a = ap.parse_args()
    rows = []
    worlds = {s: build(config_for(a.size, s)) for s in a.seeds}
    tier = MLTier.load(a.ml_load)
    for knob, vals in GRID.items():
        for v in vals:
            for adaptive in (False, True):
                xs = []
                for s in a.seeds:
                    r = run_one(worlds[s], s, a.size, a.arm, adaptive, {"aml": tier}, **{knob: v})
                    xs.append(r["system"]["laundering"]["interdiction_rate"])
                m = st.mean(xs)
                rows.append({"knob": knob, "value": v, "adaptive": adaptive, "interdiction": m, "per_seed": xs})
                print(f"{knob}={v} {'adaptive' if adaptive else 'static'} interdiction {m:.3f}", flush=True)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(rows, indent=1))


if __name__ == "__main__":
    main()
