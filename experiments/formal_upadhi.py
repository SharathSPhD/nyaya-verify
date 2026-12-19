"""Rule-base audit: the antt arm reads a vyapti as a universal statement and checks it against history.

Same studies as experiments/upadhi_eval.py. usage:
  python experiments/formal_upadhi.py --templates templates/dev --limit 40 --fires 10,20 --noises 0,0.05
The strict arm accepts no counterexample; it cannot tell a hidden condition from label noise, and it
flags every use of a rule that has any counterexample, not only the cases where the condition fails.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from certify import load  # noqa: E402
from upadhi_eval import boot  # noqa: E402
from nyaya_verify.core.verifier import Verifier, VerifierConfig  # noqa: E402
from nyaya_verify.formal import AnttArm, load_config  # noqa: E402
from nyaya_verify.synth.templates import to_pack  # noqa: E402
from nyaya_verify.synth.vyapti_study import build_study  # noqa: E402


def run(specs, n_fire, noise, seed, arm):
    per = {m: {"fault": [], "ctrl": []} for m in ("nyaya_upadhi", "formal_strict")}
    used = 0
    for s in specs:
        pack = to_pack(s)
        st = build_study(s, pack, seed, n_fire=n_fire, noise=noise)
        if st is None or not any(i.kind == "fault" for i in st.items):
            continue
        used += 1
        v = Verifier(pack, VerifierConfig())
        res = arm.check_many([(str(n), it.case, it.argument, pack, st.history) for n, it in enumerate(st.items)])
        acc = {m: {"fault": [], "ctrl": []} for m in per}
        for n, it in enumerate(st.items):
            k = "fault" if it.kind == "fault" else "ctrl"
            tr = v.verify(it.case, it.argument, st.history)
            acc["nyaya_upadhi"][k].append(any(f.subtype == "upadhi_unmet" for f in tr.findings))
            acc["formal_strict"][k].append("history" in res[str(n)].failed)
        for m in per:
            for k in ("fault", "ctrl"):
                if acc[m][k]:
                    per[m][k].append(sum(acc[m][k]) / len(acc[m][k]))
    out = {"templates": used}
    for m in per:
        f, c = per[m]["fault"], per[m]["ctrl"]
        out[m] = {"recall": round(sum(f) / len(f), 3), "recall_ci": boot(f),
                  "false_alarm": round(sum(c) / len(c), 3), "fa_ci": boot(c)}
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--templates", default="templates/dev")
    ap.add_argument("--limit", type=int, default=40)
    ap.add_argument("--fires", default="10,20")
    ap.add_argument("--noises", default="0,0.05")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    specs = load(Path(a.templates))[:a.limit]
    arm = AnttArm(load_config())
    res = {}
    for nf in map(int, a.fires.split(",")):
        for nz in map(float, a.noises.split(",")):
            r = run(specs, nf, nz, a.seed, arm)
            res[f"fire{nf}_noise{nz}"] = r
            print(f"fire={nf} noise={nz} T={r['templates']} | " + " | ".join(
                f"{m}: R={r[m]['recall']:.2f} FA={r[m]['false_alarm']:.2f}" for m in ("nyaya_upadhi", "formal_strict")), flush=True)
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(json.dumps({"params": vars(a), "results": res}, indent=1))
