"""Compute graph facts for every twin scheme and print per typology x evasion medians.
usage: python experiments/twin_features.py ~/twin-large out.jsonl
"""
import csv
import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

from nyaya_verify.features.graph import flow_facts, price_ratio

root, out = Path(sys.argv[1]), sys.argv[2]
schemes = {s["scheme_id"]: s for s in map(json.loads, (root / "aml/schemes.jsonl").open())}
rows = defaultdict(list)
for t in csv.DictReader((root / "aml/transactions.csv").open()):
    if t["scheme_id"] in schemes:
        rows[t["scheme_id"]].append(t)
res = []
for sid, s in schemes.items():
    f = flow_facts(rows[sid])
    if "benchmark_unit_value" in s["facts"]:
        f["price_ratio"] = price_ratio(rows[sid], s["facts"]["benchmark_unit_value"])
    res.append({"scheme_id": sid, "typology": s["typology"], "kind": s["kind"], "evasion": s.get("evasion", "none"), "variant": s.get("variant"), "facts": f})
Path(out).write_text("\n".join(json.dumps(r) for r in res))
by = defaultdict(list)
for r in res:
    by[(r["typology"], r["evasion"])].append(r["facts"])
keys = ["fan_in_width", "fan_out_width", "pass_through_ratio", "median_hold_hours", "cycle_length", "chain_hops",
        "cash_share", "onward_to_cash_ratio", "identical_amount_share", "round_amount_share", "price_ratio", "border_crossings"]
print("typology/evasion n | " + " ".join(k[:10] for k in keys))
for (t, e), fs in sorted(by.items()):
    print(f"{t[:22]:22} {e:6} {len(fs):3} | " + " ".join(f"{statistics.median(f.get(k, 0)):8.2f}" for k in keys for f in [fs] if False) if False else
          f"{t[:22]:22} {e:6} {len(fs):3} | " + " ".join(f"{statistics.median([f.get(k, 0) for f in fs]):8.2f}" for k in keys))
