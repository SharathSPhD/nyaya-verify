"""Transaction-monitoring alerts, simulated analyst dispositions, SAR and CTR generation (KB modules M04 and M06).

Scenarios follow the KB's scenario spec (typology, population, look-back, logic, suppression). Thresholds are in EUR-equivalent units of
the ledger and mirror the KB's USD examples (10,000 CTR; 8,000 to 9,999.99 structuring band; 18,000 total). The analyst is a simulation with stated
accuracy (below), so SARs are NOT ground truth: they carry realistic misses and false filings."""
from __future__ import annotations

import random
from collections import defaultdict
from datetime import datetime, timedelta

from .model import EPOCH, THRESHOLD

P_FILE_IF_LAUNDERING = 0.80        # analyst files a SAR on an alert that is truly part of a laundering scheme
P_FILE_IF_BENIGN = 0.03            # ... and on a benign alert (defensive filing and mistakes)
SUPPRESS_DAYS = 30
P_VICTIM_REPORTS = 0.60            # share of APP-scam victims who report to their bank (illustrative; many victims never do)
REIMBURSE_CAP_EUR = 100_000.0


def _d(ts: str) -> float:
    return (datetime.strptime(ts, "%Y-%m-%dT%H:%M:%S") - EPOCH).total_seconds() / 86400


def _date(day: float) -> str:
    return (EPOCH + timedelta(days=int(day))).strftime("%Y-%m-%d")


def run(w) -> dict:
    rng = random.Random(f"{w.cfg.seed}:reporting")
    cust_of = {a["account_id"]: a["customer_id"] for a in w.led.accounts}
    by_src, by_dst = defaultdict(list), defaultdict(list)
    for t in w.led.txns:
        by_src[t["src_account"]].append(t)
        by_dst[t["dst_account"]].append(t)
    scheme_of = {tid: s for s in w.led.schemes for tid in s["txn_ids"]}
    alerts = []

    def alert(scn, acct, rows, metric, day0, day1):
        alerts.append({"scenario": scn, "account_id": acct, "customer_id": cust_of[acct], "window_start": _date(day0), "window_end": _date(day1),
                       "txn_ids": ";".join(r["txn_id"] for r in rows), "metric": metric, "_day": day1})

    last = {}

    def suppressed(scn, acct, day):
        k = (scn, acct)
        if k in last and day - last[k] < SUPPRESS_DAYS:
            return True
        last[k] = day
        return False

    # 1 structuring: >= 2 cash deposits in [0.8T, T) and total cash deposits >= 1.8T within a rolling 10 days
    for acct, rows in by_dst.items():
        dep = sorted(((_d(t["ts"]), t) for t in rows if t["payment_format"] == "cash_deposit" and t["src_account"] == acct), key=lambda x: x[0])
        i = 0
        for j in range(len(dep)):
            while dep[j][0] - dep[i][0] > 10:
                i += 1
            win = dep[i:j + 1]
            band = [t for _, t in win if 0.8 * THRESHOLD <= t["amount"] < THRESHOLD]
            tot = sum(t["amount"] for _, t in win)
            if len(band) >= 2 and tot >= 1.8 * THRESHOLD and not suppressed("structuring", acct, dep[j][0]):
                alert("structuring", acct, [t for _, t in win], f"band_deposits={len(band)};total={tot:.0f}", win[0][0], dep[j][0])
    # 2 rapid movement of funds: outflow within 3 days is 90-110% of an inflow >= 5,000
    for acct, rows in by_dst.items():
        ins = [t for t in rows if t["src_account"] != acct and t["amount"] >= 5000 and t["payment_format"] in ("wire", "ACH")]
        outs = by_src.get(acct, [])
        if not ins or not outs:
            continue
        for t in ins:
            d0 = _d(t["ts"])
            o = [x for x in outs if x["dst_account"] != acct and 0 <= _d(x["ts"]) - d0 <= 3 and 0.9 * t["amount"] <= x["amount"] <= 1.1 * t["amount"]]
            if o and not suppressed("rapid_movement", acct, d0):
                alert("rapid_movement", acct, [t, o[0]], f"in={t['amount']:.0f};out={o[0]['amount']:.0f}", d0, _d(o[0]["ts"]))
    # 3 fan-in: >= 8 distinct senders and >= 5,000 total into an account within 10 days
    for acct, rows in by_dst.items():
        ins = sorted(((_d(t["ts"]), t) for t in rows if t["src_account"] != acct), key=lambda x: x[0])
        i = 0
        for j in range(len(ins)):
            while ins[j][0] - ins[i][0] > 10:
                i += 1
            win = ins[i:j + 1]
            if len({t["src_account"] for _, t in win}) >= 8 and sum(t["amount"] for _, t in win) >= 5000 and not suppressed("fan_in", acct, ins[j][0]):
                alert("fan_in", acct, [t for _, t in win], f"senders={len({t['src_account'] for _, t in win})}", win[0][0], ins[j][0])
    # 4 high-risk jurisdiction wires: cross-border wire >= 20,000 to a tier C country
    for t in w.led.txns:
        if t["payment_format"] == "wire" and t["amount"] >= 20000:
            cd, cs = w.acct_country.get(t["dst_account"]), w.acct_country.get(t["src_account"])
            if cd != cs and w.js[cd].tier == "C" and not suppressed("high_risk_wire", t["src_account"], _d(t["ts"])):
                alert("high_risk_wire", t["src_account"], [t], f"to={cd};amount={t['amount']:.0f}", _d(t["ts"]), _d(t["ts"]))
    # 5 cash intensity vs peer group: monthly cash deposits > 3x the sector median (businesses)
    sector = {b.account: b.sector for b in w.businesses}
    month = defaultdict(float)
    for acct in sector:
        for t in by_dst.get(acct, []):
            if t["payment_format"] == "cash_deposit" and t["src_account"] == acct:
                month[(acct, int(_d(t["ts"]) // 30))] += t["amount"]
    peers = defaultdict(list)
    for (acct, m), v in month.items():
        peers[(sector[acct], m)].append(v)
    import statistics
    for (acct, m), v in month.items():
        pm = peers[(sector[acct], m)]
        if len(pm) >= 5 and v > 3 * statistics.median(pm) and not suppressed("cash_intensity", acct, m * 30):
            rows = [t for t in by_dst[acct] if t["payment_format"] == "cash_deposit" and t["src_account"] == acct and int(_d(t["ts"]) // 30) == m]
            alert("cash_intensity", acct, rows, f"month={m};total={v:.0f}", m * 30, m * 30 + 29)
    # dispositions (simulated analyst) and SARs
    sars, ctr = [], []
    for n, a in enumerate(sorted(alerts, key=lambda a: (a["_day"], a["account_id"], a["scenario"])), 1):
        a["alert_id"] = f"TM{n:07d}"
        sids = {scheme_of[t]["scheme_id"] for t in a["txn_ids"].split(";") if t in scheme_of and scheme_of[t]["kind"] == "laundering"}
        a["evaluation_scheme_id"] = ";".join(sorted(sids))
        file = rng.random() < (P_FILE_IF_LAUNDERING if sids else P_FILE_IF_BENIGN)
        a["disposition"] = "sar_filed" if file else ("closed_no_action" if rng.random() < 0.9 else "closed_edd_requested")
        if file:
            detect = a["_day"] + rng.randint(1, 12)
            known = rng.random() < 0.85
            file_day = detect + rng.randint(3, 30 if known else 60)
            file_day = min(file_day, detect + (30 if known else 60))
            sars.append({"sar_id": f"SAR{len(sars) + 1:06d}", "alert_id": a["alert_id"], "customer_id": a["customer_id"], "account_id": a["account_id"], "scenario": a["scenario"],
                         "activity_start": a["window_start"], "activity_end": a["window_end"], "detected_on": _date(detect), "filed_on": _date(file_day),
                         "deadline_days": 30 if known else 60, "suspect_known": int(known), "continuing_activity": int(rng.random() < 0.12),
                         "narrative": f"Alert {a['alert_id']} ({a['scenario']}): {a['metric']}. Activity between {a['window_start']} and {a['window_end']} was reviewed and found unusual for the customer profile; transactions {a['txn_ids'][:80]}.",
                         "evaluation_scheme_id": a["evaluation_scheme_id"]})
    # CTR: cash deposits or withdrawals above the threshold per customer per business day
    daily = defaultdict(lambda: [0.0, []])
    for t in w.led.txns:
        if t["payment_format"] in ("cash_deposit", "cash_withdrawal"):
            acct = t["dst_account"] if t["payment_format"] == "cash_deposit" else t["src_account"]
            k = (cust_of[acct], int(_d(t["ts"])), t["payment_format"])
            daily[k][0] += t["amount"]
            daily[k][1].append(t["txn_id"])
    for (cid, day, fmt), (tot, tids) in sorted(daily.items()):
        if tot > THRESHOLD:
            ctr.append({"ctr_id": f"CTR{len(ctr) + 1:07d}", "customer_id": cid, "business_day": _date(day), "direction": "in" if fmt == "cash_deposit" else "out",
                        "total_amount": round(tot, 2), "n_txns": len(tids), "txn_ids": ";".join(tids), "due_on": _date(day + 15)})
    for a in alerts:
        a.pop("_day", None)
    # authorised-push-payment scam reports: victims of a mule_app_scam scheme report with probability P_VICTIM_REPORTS after a delay; the victim bank sends a recall
    # (camt.056, reason FRAD) and applies the reimbursement rule (illustrative: full refund up to REIMBURSE_CAP_EUR within 5 business days, as in the UK PSR regime)
    scam_reports = []
    txn_by_id = {t["txn_id"]: t for t in w.led.txns}
    for sc in sorted((x for x in w.led.schemes if x["typology"] == "mule_app_scam"), key=lambda x: x["scheme_id"]):
        mule = sc["facts"].get("subject")
        for tid in sc["txn_ids"]:
            t = txn_by_id[tid]
            if t["dst_account"] != mule or t["src_account"] == mule:
                continue
            if rng.random() >= P_VICTIM_REPORTS:
                continue
            rep_day = int(_d(t["ts"])) + rng.randint(1, 14)
            amt = t["amount"]
            refund = min(amt, REIMBURSE_CAP_EUR)
            scam_reports.append({"report_id": f"SR{len(scam_reports) + 1:06d}", "txn_id": tid, "victim_customer_id": cust_of[t["src_account"]], "reported_on": _date(rep_day),
                                 "amount": amt, "recall_message": "camt.056/FRAD", "reimbursed_amount": round(refund, 2), "reimbursed_on": _date(rep_day + 7),
                                 "scheme_id": sc["scheme_id"]})
    return {"alerts": sorted(alerts, key=lambda a: a["alert_id"]), "sars": sars, "ctrs": ctr, "scam_reports": scam_reports}


def summary(w, rep: dict) -> dict:
    from collections import Counter
    sc = Counter(a["scenario"] for a in rep["alerts"])
    files = [a for a in rep["alerts"] if a["disposition"] == "sar_filed"]
    schemes = [s for s in w.led.schemes if s["kind"] == "laundering"]
    alerted = {sid for a in rep["alerts"] for sid in a["evaluation_scheme_id"].split(";") if sid}
    sarred = {sid for s in rep["sars"] for sid in s["evaluation_scheme_id"].split(";") if sid}
    from .typologies import ALL_TYPOLOGIES
    cov = {}
    for typ in ALL_TYPOLOGIES:
        ss = [s["scheme_id"] for s in schemes if s["typology"] == typ]
        cov[typ] = {"alerted": round(sum(x in alerted for x in ss) / len(ss), 3) if ss else None, "sar_filed": round(sum(x in sarred for x in ss) / len(ss), 3) if ss else None}
    late = sum(1 for s in rep["sars"] if (datetime.strptime(s["filed_on"], "%Y-%m-%d") - datetime.strptime(s["detected_on"], "%Y-%m-%d")).days > s["deadline_days"])
    return {"alerts_by_scenario": dict(sc), "alert_to_sar_ratio": round(len(files) / max(1, len(rep["alerts"])), 4), "sars": len(rep["sars"]), "ctrs": len(rep["ctrs"]),
            "late_sars": late, "scam_reports": len(rep.get("scam_reports", [])), "typology_coverage": cov, "analyst_model": {"p_file_if_laundering": P_FILE_IF_LAUNDERING, "p_file_if_benign": P_FILE_IF_BENIGN}}
