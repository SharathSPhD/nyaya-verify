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


def run_one(world, seed, size, arm, adaptive, models, llm=None, **over) -> dict:
    tiers, agent = ARMS.get(arm, arm)
    cfg = LiveConfig(seed=seed, size=size, tiers=tiers, agent=agent, adaptive_crime=adaptive, **over)
    t = time.time()
    a = Arena(world, cfg, models=models, llm=llm).run()
    r = report(a)
    r["arm"], r["seconds"] = arm, round(time.time() - t, 1)
    return r


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", default="small")
    ap.add_argument("--seeds", type=int, nargs="+", default=[7])
    ap.add_argument("--train-seed", type=int, default=11)
    ap.add_argument("--heldout-seed", type=int, default=13)
    ap.add_argument("--arms", nargs="+", default=list(ARMS))
    ap.add_argument("--llm", choices=["claude-cli", "openai"], help="add a live-LLM arm (rules+ml+llm-agent+nyaya), one batched call per review")
    ap.add_argument("--llm-model"), ap.add_argument("--llm-url"), ap.add_argument("--max-calls", type=int, default=60)
    ap.add_argument("--out", default="results/live")
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    tier, ml_rep = train_ml(a.train_seed, a.size, heldout_seed=a.heldout_seed, out=out / "ml-aml.json")
    res = {"size": a.size, "ml_tier": ml_rep, "runs": []}
    for seed in a.seeds:
        world = build(config_for(a.size, seed))
        for arm in a.arms:
            for adaptive in (False, True):
                r = run_one(world, seed, a.size, arm, adaptive, {"aml": tier})
                r["seed"] = seed
                res["runs"].append(r)
                s = r["system"]
                print(f"seed {seed} {arm:30s} {'adaptive' if adaptive else 'static  '} interdiction {s['laundering']['interdiction_rate']} "
                      f"schemes {s['schemes']['detection_rate']} sars {s['sars']['filed']} (prec {s['sars']['precision']}) "
                      f"lawful exits {s['customer_harm']['exited_lawful_accounts']} [{r['seconds']}s]", flush=True)
        if a.llm:
            kw = {"backend": a.llm, **({"model": a.llm_model} if a.llm_model else {}), **({"base_url": a.llm_url} if a.llm_url else {}),
                  "max_calls": a.max_calls}
            for adaptive in (False, True):
                llm = LLMClient(**kw)
                from .arena import Arena as _A
                cfg = LiveConfig(seed=seed, size=a.size, tiers=("rules", "ml", "agent", "nyaya"), agent="llm", adaptive_crime=adaptive)
                t = time.time()
                ar = _A(world, cfg, models={"aml": tier}, llm=llm).run()
                r = report(ar)
                r.update(arm="rules+ml+llm-agent+nyaya", seed=seed, seconds=round(time.time() - t, 1), llm_errors=getattr(ar.agent, "errors", [])[:5])
                res["runs"].append(r)
                print("llm arm", r["system"]["sars"], "calls", llm.calls, flush=True)
    (out / "live-results.json").write_text(json.dumps(res, indent=1, default=str))
    return res


if __name__ == "__main__":
    main()
