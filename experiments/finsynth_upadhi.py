"""Upadhi audit of rule bases on finsynth v0.2 outcome histories (planted hidden conditions).
usage: python experiments/finsynth_upadhi.py --outcomes dataset/releases/v0.2-policies/outcomes --templates templates/dev
"""
import argparse
import json
from pathlib import Path

from certify import load

from nyaya_verify.core.model import HistoryCase
from nyaya_verify.core.upadhi import find_upadhi
from nyaya_verify.synth.templates import to_pack


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--outcomes", required=True)
    ap.add_argument("--templates", required=True)
    ap.add_argument("--eps", type=float, default=0.05)
    ap.add_argument("--min-counter", type=int, default=5)
    a = ap.parse_args()
    out = Path(a.outcomes)
    idx = {}
    for line in (out / "index.jsonl").read_text().splitlines():
        r = json.loads(line)
        idx[r["template"]] = r
    res = {"planted": [0, 0, 0], "control": [0, 0]}  # planted: found-right-attr, found-any, total; control: flagged, total
    for s in load(Path(a.templates)):
        name = getattr(s, "name", None) or getattr(s, "id", None)
        f = out / f"{name}.jsonl"
        if name not in idx or not f.exists():
            continue
        pack = to_pack(s)
        rows = [json.loads(x) for x in f.read_text().splitlines()]
        plant = idx[name].get("planted_upadhi")
        flagged = []
        for rule in pack.rules:
            hist = [HistoryCase(facts=r["attributes"], outcome=r["actual_outcome"], cited=r["deciding_rule"])
                    for r in rows if r["deciding_rule"] == rule.id]
            u = find_upadhi(rule, hist, eps=a.eps, min_counter=a.min_counter)
            if u:
                flagged.append((rule.id, u.condition.attr))
        if plant:
            res["planted"][2] += 1
            res["planted"][1] += bool(flagged)
            res["planted"][0] += (plant["rule_id"], plant["hidden_attr"]) in flagged
        else:
            res["control"][1] += 1
            res["control"][0] += bool(flagged)
    print(json.dumps(res))


if __name__ == "__main__":
    main()
