"""Experiment runner: the layer-ablation matrix, static versus adaptive crime, on a held-out world.

    python -m nyaya_verify.live.run --size small --seeds 7 8 9 --out results/live
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from fintwin.release import build, config_for

from .arena import Arena, LiveConfig
from .llm import LLMClient
from .metrics import report
from .train import train_ml

ARMS = {                                    # name: (tiers, agent kind)
    "rules": (("rules",), "scripted"),
    "rules+ml": (("rules", "ml"), "scripted"),
    "rules+ml+agent": (("rules", "ml", "agent"), "scripted"),
    "rules+ml+agent+nyaya": (("rules", "ml", "agent", "nyaya"), "scripted"),
    "rules+ml+faulty-agent": (("rules", "ml", "agent"), "faulty"),
    "rules+ml+faulty-agent+nyaya": (("rules", "ml", "agent", "nyaya"), "faulty"),
}


LLM_ARM = (("rules", "ml", "agent", "nyaya"), "llm")


def run_one(world, seed, size, arm, adaptive, models, llm=None, **over) -> dict:
    tiers, agent = LLM_ARM if arm.startswith("rules+ml+llm") else ARMS[arm]
    cfg = LiveConfig(seed=seed, size=size, tiers=tiers, agent=agent, adaptive_crime=adaptive, **over)
    t = time.time()
    a = Arena(world, cfg, models=models, llm=llm).run()
    r = report(a)
    r["arm"], r["seconds"] = arm, round(time.time() - t, 1)
    return r


def _seed_job(args):
    seed, size, arms, tier, llm_kw, over = args
    world = build(config_for(size, seed))
    out = []
    for arm in arms:
        for adaptive in ((True,) if arm.startswith("rules+ml+llm") and over.get("llm_adaptive_only") else (False, True)):
            llm = LLMClient(**llm_kw) if arm.startswith("rules+ml+llm") else None
            r = run_one(world, seed, size, arm, adaptive, {"aml": tier}, llm=llm)
            r["seed"] = seed
            out.append(r)
            s = r["system"]
            print(f"seed {seed} {arm:30s} {'adaptive' if adaptive else 'static  '} interdiction {s['laundering']['interdiction_rate']} "
                  f"schemes {s['schemes']['detection_rate']} sars {s['sars']['filed']} (prec {s['sars']['precision']}) "
                  f"lawful exits {s['customer_harm']['exited_lawful_accounts']} [{r['seconds']}s]", flush=True)
    return out


def summarize(runs: list[dict]) -> list[dict]:
    """Mean and 95% t-interval across seeds for the headline metrics, per arm and crime mode."""
    from statistics import mean, stdev
    t95 = {1: 12.71, 2: 4.30, 3: 3.18, 4: 2.78, 5: 2.57, 6: 2.45, 7: 2.36, 8: 2.31, 9: 2.26}
    g: dict = {}
    for r in runs:
        g.setdefault((r["arm"], r["config"]["adaptive_crime"]), []).append(r)
    rows = []
    for (arm, ad), rs in g.items():
        row = {"arm": arm, "crime": "adaptive" if ad else "static", "n_seeds": len(rs)}
        for name, f in {"interdiction": lambda r: r["system"]["laundering"]["interdiction_rate"],
                        "scheme_detection": lambda r: r["system"]["schemes"]["detection_rate"],
                        "sars": lambda r: r["system"]["sars"]["filed"],
                        "sar_precision": lambda r: r["system"]["sars"]["precision"],
                        "lawful_exits": lambda r: r["system"]["customer_harm"]["exited_lawful_accounts"]}.items():
            xs = [f(r) for r in rs if f(r) is not None]
            m = mean(xs) if xs else None
            h = t95.get(len(xs) - 1, 1.96) * stdev(xs) / len(xs) ** 0.5 if len(xs) > 1 else None
            row[name] = None if m is None else round(m, 4)
            row[name + "_ci95"] = None if h is None else round(h, 4)
        rows.append(row)
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", default="small")
    ap.add_argument("--seeds", type=int, nargs="+", default=[7])
    ap.add_argument("--train-seed", type=int, default=11)
    ap.add_argument("--heldout-seed", type=int, default=13)
    ap.add_argument("--arms", nargs="+", default=list(ARMS))
    ap.add_argument("--llm", choices=["claude-cli", "openai"], help="add a live-LLM arm (rules+ml+llm-agent+nyaya), one batched call per review")
    ap.add_argument("--llm-model"), ap.add_argument("--llm-url"), ap.add_argument("--max-calls", type=int, default=60)
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--ml-load", help="reuse a saved ML tier instead of retraining")
    ap.add_argument("--llm-only", action="store_true", help="run only the LLM arm (adaptive crime only: decoding is the bottleneck)")
    ap.add_argument("--out", default="results/live")
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    if a.ml_load:
        from ..regtech.ml import MLTier
        tier, ml_rep = MLTier.load(a.ml_load), {"loaded": a.ml_load}
    else:
        tier, ml_rep = train_ml(a.train_seed, a.size, heldout_seed=a.heldout_seed, out=out / "ml-aml.json")
    res = {"size": a.size, "ml_tier": ml_rep, "runs": []}
    llm_kw = {"backend": a.llm, **({"model": a.llm_model} if a.llm_model else {}), **({"base_url": a.llm_url} if a.llm_url else {}),
              "max_calls": a.max_calls} if a.llm else {}
    arms = ([] if a.llm_only else list(a.arms)) + (["rules+ml+llm-agent+nyaya"] if a.llm else [])
    jobs = [(seed, a.size, arms, tier, llm_kw, {"llm_adaptive_only": a.llm_only}) for seed in a.seeds]
    if a.workers > 1:
        from concurrent.futures import ProcessPoolExecutor
        with ProcessPoolExecutor(a.workers) as ex:
            for rs in ex.map(_seed_job, jobs):
                res["runs"] += rs
    else:
        for j in jobs:
            res["runs"] += _seed_job(j)
    res["summary"] = summarize(res["runs"])
    (out / "live-results.json").write_text(json.dumps(res, indent=1, default=str))
    return res


if __name__ == "__main__":
    main()
