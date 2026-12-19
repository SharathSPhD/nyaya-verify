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
    "Structuring": {"structuring"}, "Smurfing": {"structuring", "fan_in"},
    "Fan_In": {"fan_in"}, "Fan_Out": {"fan_out"},
    "Layered_Fan_In": {"fan_in", "layering_chain", "pass_through"},
    "Layered_Fan_Out": {"fan_out", "layering_chain", "pass_through"},
    "Cycle": {"round_trip"}, "Bipartite": {"fan_in", "fan_out", "layering_chain"},
    "Stacked_Bipartite": {"layering_chain", "pass_through"},
    "Gather-Scatter": {"fan_in", "pass_through"}, "Scatter-Gather": {"fan_out", "pass_through"},
    "Deposit-Send": {"pass_through"}, "Cash_Withdrawal": {"structuring", "velocity"},
    "Behavioural_Change_1": {"velocity", "profile_mismatch"}, "Behavioural_Change_2": {"velocity", "profile_mismatch"},
    "Single_large": {"profile_mismatch", "over_invoicing"}, "Over-Invoicing": {"over_invoicing"},
}


def samld(a):
    t0 = time.time()
    txns, risky, ltype = X.load_samld(a.path, a.limit, a.skip)
    mon = AMLMonitor()
    tx = mon._prep(txns)
    alerts = mon.analyze(tx)
    print("analyzed", len(tx), "txns,", len(alerts), "alerts in", round(time.time() - t0), "s", flush=True)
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
    ids = sorted(set(ins) | set(outs))
    rows, ys, last_ts = [], [], []
    scen = ("structuring", "pass_through", "fan_in", "fan_out", "velocity", "round_trip", "layering_chain")
    for acct in ids:
        i, o = ins.get(acct, []), outs.get(acct, [])
        tin, tout = sum(t.amount for t in i), sum(t.amount for t in o)
        cash = [t for t in i if t.fmt == "cash_deposit"]
        rows.append({"n_in": len(i), "n_out": len(o), "total_in": tin, "total_out": tout,
                     "pass_ratio": min(tout / tin, 2.0) if tin else 0.0, "cash_in_share": sum(t.amount for t in cash) / tin if tin else 0.0,
                     "near_threshold_cash": sum(1 for t in cash if lo <= t.amount < c.report_threshold),
                     "distinct_senders": len({t.src for t in i}), "distinct_receivers": len({t.dst for t in o}),
                     "max_in": max((t.amount for t in i), default=0.0),
                     **{f"rule_{s}": float(s in by_acct.get(acct, ())) for s in scen}})
        ys.append(int(acct in risky))
        last_ts.append(max([t.ts for t in i + o]))
    rows = [{k: float(v) for k, v in r.items()} for r in rows]
    order = sorted(range(len(ids)), key=lambda k: last_ts[k])        # temporal split: older train, newer test
    cut = int(0.7 * len(order))
    tr, te = order[:cut], order[cut:]
    X_tr, y_tr = [rows[k] for k in tr], [ys[k] for k in tr]
    X_te, y_te = [rows[k] for k in te], [ys[k] for k in te]
    neg = [k for k, y in enumerate(y_tr) if not y]
    keep = [k for k, y in enumerate(y_tr) if y] + neg[:: max(1, len(neg) // 8000)]
    tier = MLTier.train([X_tr[k] for k in keep], [y_tr[k] for k in keep], kind=a.kind)
    rule_pred = [any(r[f"rule_{s}"] for s in scen) for r in X_te]
    ml_s = [tier.score(r) for r in X_te]
    # per laundering type: share of laundering transactions with an alert on an endpoint account
    tmap = {t.id: t for t in tx}
    per = Counter(); hit = Counter(); hit_match = Counter()
    for tid, lt in ltype.items():
        t = tmap[tid]; per[lt] += 1
        if by_acct.get(t.src) or by_acct.get(t.dst):
            hit[lt] += 1
        exp = EXPECTED.get(lt)
        if exp and (exp & by_acct.get(t.src, set()) or exp & by_acct.get(t.dst, set())):
            hit_match[lt] += 1
    rep = {"dataset": "SAML-D (CC BY-NC-SA 4.0, local only)", "rows": len(tx), "accounts": len(ids), "risky_accounts": sum(ys),
           "test_pos_rate": round(sum(y_te) / len(y_te), 4), "rules": {**prf(rule_pred, y_te), "auc": round(auc([float(p) for p in rule_pred], y_te), 4)},
           "ml": {**prf([s >= 0.5 for s in ml_s], y_te), "auc": round(auc(ml_s, y_te), 4)},
           "rule_recall_by_laundering_type": {k: {"n": per[k], "any_alert_on_endpoint": round(hit[k] / per[k], 3),
                                                 "matching_scenario": round(hit_match[k] / per[k], 3) if k in EXPECTED else None,
                                                 "expected": sorted(EXPECTED.get(k, []))} for k in sorted(per)},
           "model_kind": a.kind, "top_features": list(tier.model.importances().items())[:6], "split": "temporal 70/30 by account last activity"}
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
    ml_s = [tier.score(r) for r in X_te]
    return {"dataset": "PaySim (local only)", "rows": len(rows), "fraud": sum(ys), "test_pos_rate": round(sum(y_te) / len(y_te), 5),
            "amount_rule": {**prf(simple, y_te), "auc": round(auc([float(p) for p in simple], y_te), 4)},
            "drain_rule": {**prf(rule, y_te), "auc": round(auc([float(p) for p in rule], y_te), 4)},
            "ml": {**prf([s >= 0.5 for s in ml_s], y_te), "auc": round(auc(ml_s, y_te), 4)},
            "model_kind": a.kind, "top_features": list(tier.model.importances().items())[:6], "split": "chronological 70/30 within class"}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("name", choices=["samld", "paysim"]); ap.add_argument("path")
    ap.add_argument("--limit", type=int, default=300000); ap.add_argument("--skip", type=int, default=0); ap.add_argument("--kind", default="gbt", choices=["gbt", "lightgbm", "logistic"])
    a = ap.parse_args()
    rep = {"samld": samld, "paysim": paysim}[a.name](a)
    out = Path(__file__).parents[1] / "results" / "regtech" / f"external-{a.name}{'' if a.kind == 'gbt' else '-' + a.kind}.json"
    out.write_text(json.dumps(rep, indent=1)); print(json.dumps(rep, indent=1))
