"""Direction B2: does testing the vyapti itself (upadhi) beat a rule-trace and plain statistics?

usage: python experiments/upadhi_eval.py --templates templates/dev --out results/upadhi/dev.json
Sweeps history size (cases adjudicated under the rule) and label noise. Template is the unit.
"""
from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

from certify import load

from nyaya_verify.core.verifier import Verifier, VerifierConfig
from nyaya_verify.evaluation.baselines import rule_trace
from nyaya_verify.evaluation.history_baselines import stat_subgroup, tree
from nyaya_verify.synth.templates import to_pack
from nyaya_verify.synth.vyapti_study import build_study

METHODS = ("nyaya_upadhi", "rule_trace", "stat_subgroup", "tree")


def boot(vals, n=1000, seed=0):
    rng = random.Random(seed)
    if not vals:
        return [None, None]
    ms = sorted(sum(rng.choice(vals) for _ in vals) / len(vals) for _ in range(n))
    return [round(ms[int(.025 * n)], 3), round(ms[int(.975 * n)], 3)]


def run(specs, n_fire, noise, seed, cfg: VerifierConfig):
    per_t = {m: {"fault": [], "ctrl": []} for m in METHODS}
    skipped = 0
    for s in specs:
        pack = to_pack(s)
        st = build_study(s, pack, seed, n_fire=n_fire, noise=noise)
        v = Verifier(pack, cfg)
        if st is None or not any(i.kind == "fault" for i in st.items):
            skipped += 1
            continue
        acc = {m: {"fault": [], "ctrl": []} for m in METHODS}
        for it in st.items:
            k = "fault" if it.kind == "fault" else "ctrl"
            tr = v.verify(it.case, it.argument, st.history)
            acc["nyaya_upadhi"][k].append(any(f.subtype == "upadhi_unmet" for f in tr.findings))
            acc["rule_trace"][k].append(rule_trace(it.case, it.argument, pack))
            acc["stat_subgroup"][k].append(stat_subgroup(it.case, it.argument, pack, st.history))
            acc["tree"][k].append(tree(it.case, it.argument, pack, st.history))
        for m in METHODS:
            for k in ("fault", "ctrl"):
                if acc[m][k]:
                    per_t[m][k].append(sum(acc[m][k]) / len(acc[m][k]))
    out = {"templates": len(per_t["rule_trace"]["fault"]), "skipped": skipped}
    for m in METHODS:
        f, c = per_t[m]["fault"], per_t[m]["ctrl"]
        out[m] = {"recall": round(sum(f) / len(f), 3), "recall_ci": boot(f),
                  "false_alarm": round(sum(c) / len(c), 3), "fa_ci": boot(c)}
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--templates", default="templates/dev")
    ap.add_argument("--out", default=None)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--fires", default="5,10,20,50")
    ap.add_argument("--noises", default="0,0.05,0.1,0.2")
    ap.add_argument("--eps", type=float, default=0.0)
    ap.add_argument("--min_counter", type=int, default=2)
    ap.add_argument("--coverage", type=float, default=0.8)
    a = ap.parse_args()
    specs = load(Path(a.templates))
    res = {}
    for nf in map(int, a.fires.split(",")):
        for nz in map(float, a.noises.split(",")):
            cfg = VerifierConfig(upadhi_eps=a.eps, upadhi_min_counter=a.min_counter, upadhi_coverage=a.coverage)
            r = run(specs, nf, nz, a.seed, cfg)
            res[f"fire{nf}_noise{nz}"] = r
            print(f"fire={nf:3d} noise={nz:.2f} T={r['templates']} | " + " | ".join(
                f"{m}: R={r[m]['recall']:.2f} FA={r[m]['false_alarm']:.2f}" for m in METHODS), flush=True)
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(json.dumps({"params": vars(a), "results": res}, indent=1))
