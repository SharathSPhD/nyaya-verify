"""Established-method baseline for ledger-level AML detection: graph-feature-preprocessing-style account features
(degree, burst fan-in/out, temporal pass-through, short temporal cycles via networkx, scatter-gather) + LightGBM,
the recipe of the AMLworld/IBM-AML papers (their snapml GraphFeaturePreprocessor is not installable on aarch64,
so the features are reimplemented here; cycles use networkx simple_cycles).
Trains on one release, tests on another with everything frozen.  stdlib + numpy + networkx + lightgbm.
usage: python experiments/gfp_baseline.py TRAIN_ROOT TEST_ROOT [--out f.json]
"""
from __future__ import annotations

import argparse
import csv
import json
from bisect import bisect_left
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import networkx as nx
import numpy as np

HOUR = 3600.0
CASH = {"cash_deposit", "cash_withdrawal"}
FEATS = ["n_in", "n_out", "uniq_in", "uniq_out", "sum_in", "sum_out", "out_in_ratio", "cash_share", "self_n",
         "burst_in_48h", "burst_out_48h", "passthru_72h", "median_hold_h", "cycle6", "scatter_gather", "amt_cv_out"]


def load(root: Path):
    rows = []
    for r in csv.DictReader((root / "aml/transactions.csv").open()):
        rows.append((datetime.fromisoformat(r["ts"]).timestamp(), r["src_account"], r["dst_account"], float(r["amount"]), r["payment_format"]))
    rows.sort()
    return rows


def burst(times_by_peer: list[tuple[float, str]], win: float) -> int:
    best, lo = 0, 0
    seen: dict[str, int] = {}
    for hi, (t, p) in enumerate(times_by_peer):
        seen[p] = seen.get(p, 0) + 1
        while times_by_peer[lo][0] < t - win:
            q = times_by_peer[lo][1]
            seen[q] -= 1
            if not seen[q]:
                del seen[q]
            lo += 1
        best = max(best, len(seen))
    return best


def features(rows):
    ins, outs = defaultdict(list), defaultdict(list)
    for t, s, d, a, f in rows:
        outs[s].append((t, d, a, f))
        if d != s:
            ins[d].append((t, s, a, f))
    feat = {}
    for acct in set(ins) | set(outs):
        i, o = ins.get(acct, []), outs.get(acct, [])
        o_ns = [x for x in o if x[1] != acct]
        sin, sout = sum(x[2] for x in i), sum(x[2] for x in o_ns)
        allt = len(i) + len(o)
        cash = sum(1 for x in o if x[3] in CASH) + sum(1 for x in i if x[3] in CASH)
        # temporal pass-through: share of inflow amount followed by outflow within 72h
        otimes = [x[0] for x in o_ns]
        fwd, holds = 0.0, []
        for t, _, a, _ in i:
            k = bisect_left(otimes, t)
            if k < len(otimes) and otimes[k] - t <= 72 * HOUR:
                fwd += a
                holds.append((otimes[k] - t) / HOUR)
        amts = [x[2] for x in o_ns]
        feat[acct] = {
            "n_in": len(i), "n_out": len(o_ns), "uniq_in": len({x[1] for x in i}), "uniq_out": len({x[1] for x in o_ns}),
            "sum_in": sin, "sum_out": sout, "out_in_ratio": sout / sin if sin else 0.0,
            "cash_share": cash / allt if allt else 0.0, "self_n": sum(1 for x in o if x[1] == acct),
            "burst_in_48h": burst([(x[0], x[1]) for x in i], 48 * HOUR) if i else 0,
            "burst_out_48h": burst([(x[0], x[1]) for x in o_ns], 48 * HOUR) if o_ns else 0,
            "passthru_72h": min(1.0, fwd / sin) if sin else 0.0, "median_hold_h": float(np.median(holds)) if holds else 0.0,
            "cycle6": 0, "scatter_gather": 0,
            "amt_cv_out": float(np.std(amts) / np.mean(amts)) if len(amts) > 1 and np.mean(amts) else 0.0}
    # temporal cycles (<=6) and scatter-gather in 14-day windows on non-hub nodes
    t0, t1 = rows[0][0], rows[-1][0]
    step, w = 7 * 24 * HOUR, 14 * 24 * HOUR
    times = [r[0] for r in rows]
    start = t0
    while start <= t1:
        lo, hi = bisect_left(times, start), bisect_left(times, start + w)
        g = nx.DiGraph()
        deg: dict[str, int] = defaultdict(int)
        for t, s, d, a, f in rows[lo:hi]:
            if s != d:
                deg[s] += 1
                deg[d] += 1
        for t, s, d, a, f in rows[lo:hi]:
            if s != d and deg[s] <= 40 and deg[d] <= 40:
                g.add_edge(s, d)
        for cyc in nx.simple_cycles(g, length_bound=6):
            for n in cyc:
                feat[n]["cycle6"] = max(feat[n]["cycle6"], len(cyc))
        for a in g:
            mids = list(g.successors(a))
            if len(mids) >= 3:
                tgt = defaultdict(int)
                for m in mids:
                    for b in g.successors(m):
                        if b != a:
                            tgt[b] += 1
                k = max(tgt.values(), default=0)
                if k >= 3:
                    feat[a]["scatter_gather"] = max(feat[a]["scatter_gather"], k)
                    for b, c in tgt.items():
                        if c >= 3:
                            feat[b]["scatter_gather"] = max(feat[b]["scatter_gather"], c)
        start += step
    return feat


def labels(root: Path):
    pos, dec, sch = {}, set(), []
    for line in (root / "aml/schemes.jsonl").open():
        s = json.loads(line)
        sch.append(s)
        for a in s["accounts"]:
            if s["kind"] == "laundering":
                pos[a] = s["typology"]
            else:
                dec.add(a)
    return pos, dec - set(pos), sch


def main():
    import lightgbm as lgb
    ap = argparse.ArgumentParser()
    ap.add_argument("train")
    ap.add_argument("test")
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    tr_root, te_root = Path(a.train), Path(a.test)
    ftr, fte = features(load(tr_root)), features(load(te_root))
    pos_tr, _, _ = labels(tr_root)
    accts = sorted(ftr)
    x = np.array([[ftr[k][f] for f in FEATS] for k in accts])
    y = np.array([k in pos_tr for k in accts])
    model = lgb.LGBMClassifier(n_estimators=200, learning_rate=0.05, num_leaves=31, class_weight="balanced", verbose=-1)
    model.fit(x, y)
    pos, dec, sch = labels(te_root)
    ta = sorted(fte)
    xt = np.array([[fte[k][f] for f in FEATS] for k in ta])
    pr = model.predict_proba(xt)[:, 1]
    flagged = {k for k, p in zip(ta, pr) if p >= 0.5}
    tp = len(flagged & set(pos))
    res = {"train_accounts": len(accts), "train_pos": int(y.sum()), "test_accounts": len(ta), "test_pos": len(pos),
           "flagged": len(flagged), "tp": tp, "precision": round(tp / max(1, len(flagged)), 4), "account_recall": round(tp / max(1, len(pos)), 4),
           "decoy_flagged": len(flagged & dec), "decoys": len(dec),
           "other_lawful_flagged": len(flagged - set(pos) - dec), "other_lawful": len(ta) - len(pos) - len(dec)}
    from sklearn.metrics import average_precision_score
    yt = np.array([k in pos for k in ta])
    res["prevalence"] = round(float(yt.mean()), 4)
    res["lift_over_flag_all"] = round(res["precision"] / max(1e-9, res["prevalence"]), 3)
    res["pr_auc"] = round(float(average_precision_score(yt, pr)), 4)
    res["pr_auc_baseline_flag_all"] = res["prevalence"]
    fp = len(flagged) - tp
    w = ((1 - 0.009) / 0.009) / ((len(yt) - yt.sum()) / yt.sum())   # reweight negatives to 0.9% prevalence
    res["precision_at_0.9pct_prevalence"] = round(tp / max(1e-9, tp + fp * w), 4)
    order = np.argsort(-pr)
    k = int(0.01 * len(order))
    res["precision_top_1pct_alerts"] = round(float(yt[order[:k]].mean()), 4) if k else None
    by = defaultdict(lambda: [0, 0])
    for s in sch:
        if s["kind"] == "laundering":
            by[s["typology"]][0] += 1
            by[s["typology"]][1] += any(m in flagged for m in s["accounts"])
    res["scheme_recall"] = {k: {"n": v[0], "any_member_flagged": v[1]} for k, v in sorted(by.items())}
    print(json.dumps(res, indent=1))
    if a.out:
        Path(a.out).write_text(json.dumps(res))


if __name__ == "__main__":
    main()
