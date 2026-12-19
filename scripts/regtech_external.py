"""Benchmark the RegTech tiers on external datasets downloaded locally (not bundled).

  python scripts/regtech_external.py samld /path/SAML-D.csv --limit 300000
  python scripts/regtech_external.py paysim /path/paysim.csv --limit 1000000
Prints and writes results/regtech/external-<name>.json (aggregate numbers only, no records).
"""
import argparse
import json
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "src"))
from nyaya_verify.regtech import AMLMonitor, MLTier  # noqa: E402
from nyaya_verify.regtech import external as X  # noqa: E402
from nyaya_verify.regtech.ml import auc  # noqa: E402


def prf(pred, y):
    tp = sum(p and t for p, t in zip(pred, y)); fp = sum(p and not t for p, t in zip(pred, y))
    fn = sum((not p) and t for p, t in zip(pred, y))
    return {"precision": round(tp / (tp + fp), 4) if tp + fp else 0.0, "recall": round(tp / (tp + fn), 4) if tp + fn else 0.0,
            "flagged": tp + fp}


# Scenario that must fire for a SAML-D laundering typology to count as caught (rule recall by type).
EXPECTED = {
    "Structuring": {"structuring", "fan_in"}, "Smurfing": {"structuring", "fan_in"},
    "Fan_In": {"fan_in"}, "Fan_Out": {"fan_out"},
    "Layered_Fan_In": {"fan_in", "layering_chain", "pass_through"},
    "Layered_Fan_Out": {"fan_out", "layering_chain", "pass_through"},
    "Cycle": {"round_trip", "layering_chain"}, "Bipartite": {"fan_in", "fan_out", "layering_chain"},
    "Stacked_Bipartite": {"layering_chain", "pass_through"}, "Stacked Bipartite": {"layering_chain", "pass_through"},
    "Gather-Scatter": {"fan_in", "pass_through"}, "Scatter-Gather": {"fan_out", "pass_through"},
    "Deposit-Send": {"pass_through"}, "Cash_Withdrawal": {"structuring", "velocity"},
    "Behavioural_Change_1": {"behaviour_change", "velocity", "profile_mismatch"},
    "Behavioural_Change_2": {"behaviour_change", "velocity", "profile_mismatch"},
    "Single_large": {"profile_mismatch", "over_invoicing"}, "Over-Invoicing": {"over_invoicing"},
}


def featurize(mon, tx, ltype):
    """Account features, rule flags and labels computed only from the transactions in `tx` (one time window)."""
    alerts = mon.analyze(tx)
    by_acct = defaultdict(set)
    for al in alerts:
        by_acct[al.account].add(al.scenario)
        for x in al.details.get("accounts", []):
            by_acct[x].add(al.scenario)
    ins, outs = defaultdict(list), defaultdict(list)
    for t in tx:
        ins[t.dst].append(t); outs[t.src].append(t)
    c = mon.cfg
    lo = c.report_threshold * (1 - c.structuring_band)
    risky = {a for t in tx if t.id in ltype for a in (t.src, t.dst)}
    ids = sorted(set(ins) | set(outs))
    rows, ys = [], []
    scen = ("structuring", "pass_through", "fan_in", "fan_out", "velocity", "round_trip", "layering_chain")
    for acct in ids:
        i, o = ins.get(acct, []), outs.get(acct, [])
        tin, tout = sum(t.amount for t in i), sum(t.amount for t in o)
        cash = [t for t in i if t.fmt == "cash_deposit"]
        rows.append({k: float(v) for k, v in {
            "n_in": len(i), "n_out": len(o), "total_in": tin, "total_out": tout,
            "pass_ratio": min(tout / tin, 2.0) if tin else 0.0, "cash_in_share": sum(t.amount for t in cash) / tin if tin else 0.0,
            "near_threshold_cash": sum(1 for t in cash if lo <= t.amount < c.report_threshold),
            "distinct_senders": len({t.src for t in i}), "distinct_receivers": len({t.dst for t in o}),
            "max_in": max((t.amount for t in i), default=0.0),
            **{f"rule_{s}": float(s in by_acct.get(acct, ())) for s in scen}}.items()})
        ys.append(int(acct in risky))
    return ids, rows, ys, by_acct, scen


def best_f1_threshold(scores, y):
    """Threshold maximising F1 on this set (one sweep over the sorted scores)."""
    pos = sum(y)
    best, thr, tp, fp = -1.0, 0.5, 0, 0
    order = sorted(zip(scores, y), key=lambda p: -p[0])
    for i, (sc, t) in enumerate(order):
        tp += t; fp += 1 - t
        if i + 1 < len(order) and order[i + 1][0] == sc:
            continue
        f1 = 2 * tp / (tp + fp + pos)
        if f1 > best:
            best, thr = f1, sc
    return best, thr


def pr_auc(scores, y):
    """Average precision (area under the precision-recall curve, step interpolation)."""
    pos = sum(y)
    if not pos:
        return float("nan")
    tp = fp = 0; ap = 0.0
    for s, t in sorted(zip(scores, y), key=lambda p: -p[0]):
        tp += t; fp += 1 - t
        if t:
            ap += (tp / (tp + fp)) / pos
    return ap


def at_recall(scores, y, target):
    """Precision when the threshold is set to reach `target` recall on this set."""
    pos = sum(y); tp = fp = 0
    for s, t in sorted(zip(scores, y), key=lambda p: -p[0]):
        tp += t; fp += 1 - t
        if tp >= target * pos:
            return round(tp / (tp + fp), 4), tp + fp
    return 0.0, tp + fp


def at_budget(scores, y, frac):
    k = max(1, int(frac * len(y)))
    top = sorted(zip(scores, y), key=lambda p: -p[0])[:k]
    return {"flagged": k, "precision": round(sum(t for _, t in top) / k, 4),
            "recall": round(sum(t for _, t in top) / (sum(y) or 1), 4)}


def samld(a):
    """Windowed protocol (no look-ahead): consecutive time windows train 50% / validation 20% / test 30% of
    the transactions. Features, rule flags and labels of each window use only that window's transactions;
    the model is fitted on the train window, the alert threshold is picked on the validation window
    (best F1) and frozen, then applied to the test window."""
    t0 = time.time()
    txns, _, ltype = X.load_samld(a.path, a.limit, a.skip)
    mon = AMLMonitor()
    tx = mon._prep(txns)
    n = len(tx)
    cuts = [0, int(0.5 * n), int(0.7 * n), n]
    del txns
    feat, sizes, test_laund = {}, {}, {}
    for m, k in enumerate(("train", "val", "test")):
        w = tx[cuts[m]:cuts[m + 1]]
        sizes[k] = len(w)
        if k == "test":
            test_laund = {t.id: t for t in w if t.id in ltype}
        ids_, rows_, ys_, by_, scen_ = featurize(mon, w, ltype)
        feat[k] = (ids_, rows_, ys_, by_ if k == "test" else None, scen_)
        del w
        print(k, "featurized", round(time.time() - t0), "s", flush=True)
    del tx
    scen = feat["train"][4]
    ids_tr, X_tr, y_tr, _, _ = feat["train"]
    _, X_va, y_va, _, _ = feat["val"]
    ids_te, X_te, y_te, by_acct, _ = feat["test"]
    neg = [k for k, y in enumerate(y_tr) if not y]
    keep = [k for k, y in enumerate(y_tr) if y] + neg[:: max(1, len(neg) // 8000)]
    kinds = a.kind.split(",")
    tiers = {kd: MLTier.train([X_tr[k] for k in keep], [y_tr[k] for k in keep], kind=kd) for kd in kinds}
    va_all = {kd: [t.score(r) for r in X_va] for kd, t in tiers.items()}
    thr_all, f1_all = {}, {}
    for kd, va_s in va_all.items():
        best, thr = best_f1_threshold(va_s, y_va)
        thr_all[kd], f1_all[kd] = thr, best
    rule_pred = [any(r[f"rule_{s}"] for s in scen) for r in X_te]
    ml_all = {kd: [t.score(r) for r in X_te] for kd, t in tiers.items()}
    rule_s = [float(p) for p in rule_pred]
    # per laundering type, test window only: caught = a scenario mapped to that typology fired on an endpoint
    tmap = test_laund
    per = Counter(); hit = Counter(); hit_match = Counter()
    for tid, lt in ltype.items():
        t = tmap.get(tid)
        if t is None:
            continue
        per[lt] += 1
        if by_acct.get(t.src) or by_acct.get(t.dst):
            hit[lt] += 1
        exp = EXPECTED.get(lt)
        if exp and (exp & by_acct.get(t.src, set()) or exp & by_acct.get(t.dst, set())):
            hit_match[lt] += 1
    pos_rate = {k: round(sum(feat[k][2]) / len(feat[k][2]), 4) for k in feat}
    rep = {"dataset": "SAML-D (CC BY-NC-SA 4.0, local only)", "rows": n,
           "protocol": "windowed: transactions ordered by time, train 50% / validation 20% / test 30%; every window featurized "
                       "and labelled from its own transactions only; threshold chosen on validation (best F1) and frozen",
           "windows": {k: {"txns": sizes[k], "accounts": len(feat[k][0]), "risky_accounts": sum(feat[k][2])} for k in sizes},
           "positive_rate": pos_rate,
           "rules": {**prf(rule_pred, y_te), "auc": round(auc(rule_s, y_te), 4), "pr_auc": round(pr_auc(rule_s, y_te), 4)},
           "ml": {kd: {"threshold": thr_all[kd], "validation_f1": round(f1_all[kd], 4),
                       **prf([x >= thr_all[kd] for x in ml_all[kd]], y_te), "auc": round(auc(ml_all[kd], y_te), 4),
                       "pr_auc": round(pr_auc(ml_all[kd], y_te), 4),
                       "precision_at_recall": {str(r): at_recall(ml_all[kd], y_te, r) for r in (0.5, 0.8, 0.9)},
                       "alert_budget": {f"{f:.1%}": at_budget(ml_all[kd], y_te, f) for f in (0.005, 0.01, 0.05)},
                       "top_features": list(tiers[kd].model.importances().items())[:6]} for kd in tiers},
           "baseline_pr_auc": round(sum(y_te) / len(y_te), 4),
           "rule_recall_by_laundering_type": {k: {"n": per[k], "any_alert_on_endpoint": round(hit[k] / per[k], 3),
                                                  "matching_scenario": round(hit_match[k] / per[k], 3) if k in EXPECTED else None,
                                                  "expected": sorted(EXPECTED.get(k, []))} for k in sorted(per)},
           "model_kinds": kinds}
    return rep


def paysim(a):
    rows, ys = [], []
    for f, y in X.paysim_rows(a.path, a.limit):
        rows.append(f); ys.append(y)
    pos = [k for k, y in enumerate(ys) if y]; neg = [k for k, y in enumerate(ys) if not y]
    cut_p, cut_n = int(0.7 * len(pos)), int(0.7 * len(neg))          # chronological split (file is time ordered)
    tr = pos[:cut_p] + neg[:cut_n][:: max(1, cut_n // 8000)]
    te = pos[cut_p:] + neg[cut_n:]
    tier = MLTier.train([rows[k] for k in tr], [ys[k] for k in tr], kind=a.kind)
    X_te, y_te = [rows[k] for k in te], [ys[k] for k in te]
    rule = [r["amount"] >= 200000 or r["drain"] or r["amount_vs_balance"] >= 0.98 and (r["t_transfer"] or r["t_cashout"]) for r in X_te]
    simple = [r["amount"] >= 200000 for r in X_te]
    ml_all = {kd: [t.score(r) for r in X_te] for kd, t in tiers.items()}
    return {"dataset": "PaySim (local only)", "rows": len(rows), "fraud": sum(ys), "test_pos_rate": round(sum(y_te) / len(y_te), 5),
            "amount_rule": {**prf(simple, y_te), "auc": round(auc([float(p) for p in simple], y_te), 4)},
            "drain_rule": {**prf(rule, y_te), "auc": round(auc([float(p) for p in rule], y_te), 4)},
            "ml": {**prf([s >= 0.5 for s in ml_s], y_te), "auc": round(auc(ml_s, y_te), 4)},
            "model_kind": a.kind, "top_features": list(tier.model.importances().items())[:6], "split": "chronological 70/30 within class"}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("name", choices=["samld", "paysim"]); ap.add_argument("path")
    ap.add_argument("--limit", type=int, default=300000); ap.add_argument("--skip", type=int, default=0); ap.add_argument("--kind", default="gbt")
    a = ap.parse_args()
    rep = {"samld": samld, "paysim": paysim}[a.name](a)
    out = Path(__file__).parents[1] / "results" / "regtech" / f"external-{a.name}.json"
    out.write_text(json.dumps(rep, indent=1)); print(json.dumps(rep, indent=1))
