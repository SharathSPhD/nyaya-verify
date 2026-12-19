"""Detect schemes from the UNLABELLED ledger: per-account sliding windows with a 2-hop expansion, then the graph rules.
No scheme_id, label, typology or decoy column is read for detection; they are used only to score.
usage: python experiments/twin_detect.py ROOT [--window-days 30] [--step-days 15] [--scale 1.0] [--skip-rules G-TRADE-OVERINVOICE]
Scoring: an account is positive if it belongs to a laundering scheme's account list. Reports account-level
precision/recall, scheme-level recall (any member flagged) by typology, and the flag rate on decoy and lawful accounts.
"""
from __future__ import annotations

import argparse
import csv
import json
import operator
import sys
from bisect import bisect_left
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).parents[1] / "src"))
from nyaya_verify.features.graph import flow_facts

OPS = {"ge": operator.ge, "le": operator.le, "eq": operator.eq, "gt": operator.gt, "lt": operator.lt}
RULES = yaml.safe_load((Path(__file__).parents[1] / "configs/rulesets/aml_graph_rules.yaml").read_text())["rules"]


def decide(f, rules, scale=1.0):
    def thr(c):
        v = c[2]
        if scale == 1.0 or c[1] == "eq" or isinstance(v, bool):
            return v
        return v * scale if c[1] == "ge" else v / scale   # scale>1 makes every threshold stricter
    hit = [r for r in rules if all(c[0] in f and OPS[c[1]](f[c[0]], thr(c)) for c in r["when"])]
    if not hit:
        return None
    top = max(r["priority"] for r in hit)
    ts = sorted({r["typology"] for r in hit if r["priority"] == top})
    return ts[0] if len(ts) == 1 else "CONFLICT"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("root")
    ap.add_argument("--window-days", type=int, default=30)
    ap.add_argument("--step-days", type=int, default=15)
    ap.add_argument("--scale", type=float, default=1.0)
    ap.add_argument("--max-window-txns", type=int, default=60)
    ap.add_argument("--hub-degree", type=int, default=30)
    ap.add_argument("--skip-rules", default="G-TRADE-OVERINVOICE")
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    root = Path(a.root)
    rules = [r for r in RULES if r["id"] not in set(a.skip_rules.split(","))]
    ctry = {}
    if (root / "aml/accounts.csv").exists():
        ctry = {r["account_id"]: r.get("country", "") for r in csv.DictReader((root / "aml/accounts.csv").open())}
    rows, t = [], []
    for r in csv.DictReader((root / "aml/transactions.csv").open()):
        r = {k: r.get(k, "") for k in ("ts", "src_account", "dst_account", "amount", "payment_format", "src_country", "dst_country")}
        r["src_country"] = r["src_country"] or ctry.get(r["src_account"], "")
        r["dst_country"] = r["dst_country"] or ctry.get(r["dst_account"], "")
        rows.append(r)
    rows.sort(key=lambda r: r["ts"])
    t = [datetime.fromisoformat(r["ts"]) for r in rows]
    by = defaultdict(list)
    for i, r in enumerate(rows):
        by[r["src_account"]].append(i)
        if r["dst_account"] != r["src_account"]:
            by[r["dst_account"]].append(i)

    def window(acct, lo, hi):
        ix = by[acct]
        times = [t[i] for i in ix]
        return ix[bisect_left(times, lo):bisect_left(times, hi)]

    wd, sd = timedelta(days=a.window_days), timedelta(days=a.step_days)
    flagged = {}   # account -> typology of its first flagged window
    n_windows = 0
    for acct, ix in by.items():
        if len(ix) < 2:
            continue
        start = t[ix[0]]
        end = t[ix[-1]]
        while start <= end:
            sel = window(acct, start, start + wd)
            start += sd
            if len(sel) < 2 or len(sel) > a.max_window_txns:
                continue
            cps = {rows[i]["src_account"] for i in sel} | {rows[i]["dst_account"] for i in sel}
            cps.discard(acct)
            ids = set(sel)
            lo, hi = t[sel[0]] - timedelta(days=7), t[sel[-1]] + timedelta(days=7)
            for cp in cps:
                near = window(cp, lo, hi)
                if len(near) <= a.hub_degree:
                    ids.update(near)
            n_windows += 1
            f = flow_facts([rows[i] for i in sorted(ids)])
            d = decide(f, rules, a.scale)
            if d:
                flagged.setdefault(acct, d)
    sch = [json.loads(x) for x in (root / "aml/schemes.jsonl").open()]
    pos, neg_decoy = {}, set()
    for s in sch:
        for acc in s["accounts"]:
            (pos.setdefault(acc, s["typology"]) if s["kind"] == "laundering" else neg_decoy.add(acc))
    tp = sum(1 for x in flagged if x in pos)
    fl_decoy = sum(1 for x in flagged if x in neg_decoy and x not in pos)
    fl_other = len(flagged) - tp - fl_decoy
    active = len(by)
    res = {"windows": n_windows, "active_accounts": active, "flagged_accounts": len(flagged), "laundering_accounts": len(pos),
           "tp": tp, "precision": round(tp / max(1, len(flagged)), 4), "account_recall": round(tp / max(1, len(pos)), 4),
           "flagged_decoy_accounts": fl_decoy, "decoy_accounts": len(neg_decoy), "flagged_other_lawful": fl_other,
           "lawful_accounts": active - len(pos) - len(neg_decoy)}
    n_all = max(1, res["active_accounts"])
    res["prevalence"] = round(len(pos) / n_all, 4)
    res["lift_over_flag_all"] = round(res["precision"] / max(1e-9, res["prevalence"]), 3)
    fp = len(flagged) - tp
    w = ((1 - 0.009) / 0.009) / ((n_all - len(pos)) / max(1, len(pos)))
    res["precision_at_0.9pct_prevalence"] = round(tp / max(1e-9, tp + fp * w), 4)
    by_t = defaultdict(lambda: [0, 0, 0])
    for s in sch:
        if s["kind"] != "laundering":
            continue
        b = by_t[s["typology"]]
        b[0] += 1
        b[1] += any(x in flagged for x in s["accounts"])
        b[2] += any(flagged.get(x) == s["typology"] for x in s["accounts"])
    res["scheme_recall"] = {k: {"n": v[0], "any_member_flagged": v[1], "right_typology": v[2]} for k, v in sorted(by_t.items())}
    print(json.dumps(res, indent=1))
    if a.out:
        Path(a.out).write_text(json.dumps(res))


if __name__ == "__main__":
    main()
