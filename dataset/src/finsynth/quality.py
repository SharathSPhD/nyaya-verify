"""Quality gates: integrity, label consistency, synthetic-identifier (PII-safety) scan, rule-baseline utility."""
from __future__ import annotations

import re
import statistics
from collections import Counter, defaultdict
from datetime import datetime, timedelta


def _d(s): return datetime.fromisoformat(s)


def integrity(led) -> dict:
    ids = [t["txn_id"] for t in led.txns]
    acc = {a["account_id"] for a in led.accounts}
    ix = {t["txn_id"]: t for t in led.txns}
    bad_fk = sum(1 for t in led.txns if t["src_account"] not in acc or t["dst_account"] not in acc)
    inconsistent = 0
    for s in led.schemes:
        for tid in s["txn_ids"]:
            t = ix[tid]
            if t["scheme_id"] != s["scheme_id"] or (t["label"] == 1) != (s["kind"] == "laundering") or (s["kind"] == "laundering" and t["typology"] != s["typology"]):
                inconsistent += 1
    unlabeled_label = sum(1 for t in led.txns if t["label"] == 1 and not t["scheme_id"])
    return {"unique_txn_ids": len(ids) == len(set(ids)), "bad_foreign_keys": bad_fk, "label_inconsistencies": inconsistent,
            "labelled_without_scheme": unlabeled_label, "non_positive_amounts": sum(1 for t in led.txns if t["amount"] <= 0)}


_REAL = {"iban": re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b"), "email": re.compile(r"[\w.]+@[\w.]+"), "phone": re.compile(r"\+\d[\d\- ]{7,}")}


def synthetic_id_scan(led) -> dict:
    ok_iban = ok_mail = ok_ph = 0
    viol = Counter()
    for a in led.accounts:
        if a["account_id"].startswith("XX00SYNT"): ok_iban += 1
        else: viol["iban"] += 1
    for c in led.customers:
        if c["email"].endswith("@example.invalid"): ok_mail += 1
        else: viol["email"] += 1
        if c["phone"].startswith("+1-555-01"): ok_ph += 1
        else: viol["phone"] += 1
    return {"accounts_reserved_iban": ok_iban, "emails_reserved_domain": ok_mail, "phones_fictional_range": ok_ph, "violations": dict(viol)}


def rule_baseline(led) -> dict:
    """Transparent rules, one per typology family; scheme-level recall and decoy false-alert rate."""
    by_src, by_dst = defaultdict(list), defaultdict(list)
    for t in led.txns:
        by_src[t["src_account"]].append(t); by_dst[t["dst_account"]].append(t)
    flagged: dict[str, set] = defaultdict(set)
    for a, ts in by_src.items():
        cash = sorted(_d(t["ts"]) for t in ts if t["payment_format"] == "cash_deposit" and 9000 <= t["amount"] < 10000)
        if any(cash[i + 2] - cash[i] <= timedelta(days=14) for i in range(len(cash) - 2)): flagged["structuring"].add(a)
        big = sorted(_d(t["ts"]) for t in ts if t["payment_format"] == "wire" and t["amount"] >= 5000)
        if any((big[i + 5] - big[i]).days < 3 for i in range(len(big) - 5)): flagged["fan_out_layering"].add(a)
    for a, ts in by_dst.items():
        ins = sorted(((_d(t["ts"]), t["src_account"], t["amount"]) for t in ts if t["payment_format"] == "wire" and t["amount"] >= 2000))
        for i in range(len(ins)):
            win = {s for d, s, _x in ins if 0 <= (d - ins[i][0]).days < 4}
            if len(win) >= 8: flagged["smurfing_fan_in"].add(a); break
        outs = sorted(((_d(t["ts"]), t["amount"]) for t in by_src.get(a, []) if t["payment_format"] == "wire" and t["amount"] >= 5000))
        hits = 0
        for d, _s, x in ins:
            if any(0 <= (od - d).total_seconds() < 86400 and ox >= 0.9 * x for od, ox in outs): hits += 1
        if hits >= 3: flagged["rapid_pass_through"].add(a)
    adj = defaultdict(list)
    for t in led.txns:
        if t["amount"] >= 15000: adj[t["src_account"]].append(t["dst_account"])
    for a in list(adj):
        stack = [(a, 0)]; seen = {a}
        while stack:
            u, dpt = stack.pop()
            if dpt >= 6: continue
            for v in adj.get(u, []):
                if v == a and dpt >= 2: flagged["cycle"].add(a); stack = []; break
                if v not in seen: seen.add(v); stack.append((v, dpt + 1))
    typ_of = {}
    res = {}
    schemes = led.schemes
    for typ in ["structuring", "smurfing_fan_in", "fan_out_layering", "cycle", "rapid_pass_through", "trade_over_invoicing"]:
        ss = [s for s in schemes if s["typology"] == typ]
        hit = sum(1 for s in ss if set(s["accounts"]) & flagged.get(typ, set()))
        res[typ] = {"schemes": len(ss), "recall": round(hit / len(ss), 3) if ss else None, "rule": "implemented" if typ != "trade_over_invoicing" else "none (needs goods-price data)"}
    by_var: dict = {}
    for typ, rule in (("cycle", "cycle"), ("rapid_pass_through", "rapid_pass_through"), ("structuring", "structuring"), ("smurfing_fan_in", "smurfing_fan_in")):
        for s_ in (x for x in schemes if x["typology"] == typ and "variant" in x):
            k = f"{typ}/{s_['variant']}/{s_['evasion']}"
            d = by_var.setdefault(k, [0, 0]); d[0] += 1; d[1] += bool(set(s_["accounts"]) & flagged.get(rule, set()))
    if by_var:
        res["recall_by_variant"] = {k: {"schemes": v[0], "recall": round(v[1] / v[0], 3)} for k, v in sorted(by_var.items())}
    dec = [s for s in schemes if s["kind"] != "laundering"]
    anyflag = set().union(*flagged.values()) if flagged else set()
    res["decoy_false_alert_rate"] = round(sum(1 for s in dec if set(s["accounts"]) & anyflag) / max(1, len(dec)), 3)
    return res


def amount_summary(led) -> dict:
    a = [t["amount"] for t in led.txns]
    q = statistics.quantiles(a, n=100)
    return {"n": len(a), "p50": q[49], "p90": q[89], "p99": q[98], "illicit_share": round(sum(t["label"] for t in led.txns) / len(led.txns), 5)}
