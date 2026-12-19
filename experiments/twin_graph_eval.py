"""Score typology rules over twin graph facts, per typology x evasion, with a naive amount baseline.
usage: python experiments/twin_graph_eval.py feats.jsonl
"""
import json
import operator
import sys
from collections import defaultdict
from pathlib import Path

import yaml

OPS = {"ge": operator.ge, "le": operator.le, "eq": operator.eq, "gt": operator.gt, "lt": operator.lt}
rules = yaml.safe_load((Path(__file__).parents[1] / "configs/rulesets/aml_graph_rules.yaml").read_text())["rules"]


def decide(f):
    hit = [r for r in rules if all(c[0] in f and OPS[c[1]](f[c[0]], c[2]) for c in r["when"])]
    if not hit:
        return None
    top = max(r["priority"] for r in hit)
    ts = sorted({r["typology"] for r in hit if r["priority"] == top})
    return ts[0] if len(ts) == 1 else "CONFLICT"


def naive(f):   # the usual amount rule: big total or large single-ticket flow
    return f["total_amount"] >= 50_000


rows = [json.loads(x) for x in Path(sys.argv[1]).read_text().splitlines()]
LAUNDER = {r["typology"] for r in rows if r["kind"] == "laundering"}
agg = defaultdict(lambda: [0, 0, 0, 0])   # n, flagged, right typology, naive flagged
for r in rows:
    d = decide(r["facts"])
    a = agg[(r["typology"], r["evasion"])]
    a[0] += 1
    a[1] += d is not None
    a[2] += d == r["typology"]
    a[3] += naive(r["facts"])
tot = defaultdict(lambda: [0, 0, 0, 0])
for (t, e), a in sorted(agg.items()):
    k = "laundering" if t in LAUNDER else "benign"
    for i in range(4):
        tot[k][i] += a[i]
    print(f"{t:26} {e:6} n={a[0]:3} flagged={a[1]:3} typology_right={a[2]:3} naive_flagged={a[3]:3}")
var = defaultdict(lambda: [0, 0, 0])
for r in rows:
    if r.get("variant"):
        d = decide(r["facts"])
        v = var[(r["typology"], r["variant"])]
        v[0] += 1
        v[1] += d is not None
        v[2] += d == r["typology"]
for (t, vname), (n, fl, ok) in sorted(var.items()):
    print(f"variant {t}/{vname}: n={n} flagged={fl} typology_right={ok}")
print({k: dict(zip(("n", "flagged", "typology_right", "naive_flagged"), v)) for k, v in tot.items()})
