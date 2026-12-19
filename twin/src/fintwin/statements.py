"""Account balances, direct-debit returns, card chargebacks and statements (camt.053 / MT940).

Statements replay the finished ledger from the SAME opening balances the simulation used (settlement.py). Lawful person accounts are balance-constrained during simulation
(a shortfall changes behaviour: returned debits, retries, smaller payments, declines), so those accounts never go negative; crime flows and business accounts are not constrained and may
overdraw, which is reported. Direct-debit returns (pacs.004, AM04) and all other declined attempts come from the simulation's `declines`, not from the replay. A share of card purchases is disputed and charged back 10 to 40 days later (illustrative
rate). Statements are generated per account and 30-day period, in the account's currency, MT940 for banks without ISO 20022 migration."""
from __future__ import annotations

import random
from collections import defaultdict
from datetime import datetime, timedelta

from . import messages as M
from .model import EPOCH
from .refdata import FX_EUR, ZERO_DEC, ccy_of

P_CHARGEBACK = 0.006
PERIOD_DAYS = 30


def _day(ts: str) -> float:
    return (datetime.strptime(ts, "%Y-%m-%dT%H:%M:%S") - EPOCH).total_seconds() / 86400


def _date(day: float) -> str:
    return (EPOCH + timedelta(days=int(day))).strftime("%Y-%m-%d")


def build_statements(w) -> None:
    rng = random.Random(f"{w.cfg.seed}:statements")
    days = w.cfg.days
    acct = {a["account_id"]: a for a in w.led.accounts}
    from .settlement import opening_balance
    ob = getattr(w, "opening_balance", {})
    bal = {aid: ob.get(aid, opening_balance(a["monthly_income"])) for aid, a in acct.items()}
    opening = dict(bal)
    events = []                                   # (day, order, account, signed EUR, txn_id, text)
    for t in w.led.txns:
        d = _day(t["ts"])
        events.append((d, 0, t))
    cb_events = []
    for t in w.led.txns:
        if t["payment_format"] == "card_purchase" and rng.random() < P_CHARGEBACK:
            d = _day(t["ts"]) + rng.uniform(10, 40)
            if d < days:
                cb_events.append((d, 1, t))
    events += cb_events
    events.sort(key=lambda e: (e[0], e[1], e[2]["txn_id"]))
    entries = defaultdict(list)                   # account -> [(day, signed, txn_id, text)]
    returns, chargebacks = [], []
    minbal = dict(bal)
    for d, kind, t in events:
        s, r, amt, fmt = t["src_account"], t["dst_account"], t["amount"], t["payment_format"]
        if kind == 1:                             # chargeback: merchant refunds the cardholder
            entries[r].append((d, -amt, t["txn_id"], f"CHARGEBACK {t['txn_id']}"))
            entries[s].append((d, amt, t["txn_id"], f"CHARGEBACK {t['txn_id']}"))
            bal[r] -= amt
            bal[s] += amt
            chargebacks.append({"chargeback_id": f"CB{len(chargebacks) + 1:06d}", "txn_id": t["txn_id"], "cardholder_account": s, "merchant_account": r, "amount": amt,
                                "filed_on": _date(d), "reason": rng.choice(["fraud_not_recognised", "goods_not_received", "duplicate_processing"]), "outcome": "refunded"})
            minbal[r] = min(minbal[r], bal[r])
            continue
        if fmt == "cash_deposit":
            entries[s].append((d, amt, t["txn_id"], "CASH DEPOSIT"))
            bal[s] += amt
        elif fmt == "cash_withdrawal":
            entries[s].append((d, -amt, t["txn_id"], "CASH WITHDRAWAL"))
            bal[s] -= amt
        else:
            entries[s].append((d, -amt, t["txn_id"], f"{fmt} TO {r}"))
            entries[r].append((d, amt, t["txn_id"], f"{fmt} FROM {s}"))
            bal[s] -= amt
            bal[r] += amt
            minbal[s] = min(minbal[s], bal[s])
    for a in bal:
        minbal[a] = min(minbal[a], bal[a])
    stmts = []
    seq = 0
    for aid in sorted(entries):
        a = acct[aid]
        bank = w._bank_by_id[a["bank_id"]]
        ccy = ccy_of(a["country"])
        fx = FX_EUR[ccy]
        conv = (lambda x: round(x / fx)) if ccy in ZERO_DEC else (lambda x: round(x / fx, 2))
        ens = sorted(entries[aid])
        run = opening[aid]
        n = 0
        for p0 in range(0, days, PERIOD_DAYS):
            ps = [e for e in ens if p0 <= e[0] < p0 + PERIOD_DAYS]
            if not ps:
                continue
            op_eur = run
            rows, run_c = [], conv(op_eur)
            for d, sgn, tid, text in ps:
                c = conv(sgn)
                rows.append({"date": _date(d), "amount": c, "ref": tid, "text": text})
                run_c = round(run_c + c, 2)
                run += sgn
            n += 1
            seq += 1
            st = {"ref": f"ST{seq:09d}", "account": aid, "seq": n, "ccy": ccy, "opening": conv(op_eur), "closing": run_c, "from_date": _date(p0), "to_date": _date(min(days - 1, p0 + PERIOD_DAYS - 1)), "entries": rows}
            mx = bank["mx_native"]
            body = M.build_camt053(st, bank["bic"]) if mx else M.build_mt940(st, bank["bic"])
            stmts.append({"statement_id": st["ref"], "account_id": aid, "bank_bic": bank["bic"], "type": "camt.053" if mx else "MT940", "format": "MX" if mx else "MT",
                          "currency": ccy, "from_date": st["from_date"], "to_date": st["to_date"], "opening_balance": st["opening"], "closing_balance": st["closing"], "n_entries": len(rows), "body": body})
    for x in sorted(getattr(w, "declines", []), key=lambda x: x["attempt_id"]):     # attempts that behaviour under a balance constraint did not execute
        if x["fmt"] == "DD":
            returns.append({"return_id": f"RT{len(returns) + 1:06d}", "attempt_id": x["attempt_id"], "debtor_account": x["debtor"], "creditor_account": x["creditor"], "amount": round(x["amount"], 2),
                            "returned_on": _date(x["day"] + 2), "reason_code": x["reason"], "message": "pacs.004"})
    w.eco_declines = [{"attempt_id": x["attempt_id"], "ts_day": round(x["day"], 3), "debtor_account": x["debtor"], "creditor_account": x["creditor"], "amount": round(x["amount"], 2),
                       "payment_format": x["fmt"], "reason": x["reason"]} for x in getattr(w, "declines", [])]
    over = [a for a, m in minbal.items() if m < 0]
    w.eco_statements, w.eco_returns, w.eco_chargebacks = stmts, returns, chargebacks
    w.eco_balances = {"accounts": len(bal), "overdrawn_accounts": len(over), "overdrawn_share": round(len(over) / max(1, len(bal)), 4),
                      "dd_returns": len(returns), "dd_return_rate": round(len(returns) / max(1, len(returns) + sum(1 for t in w.led.txns if t["payment_format"] == "DD")), 4),
                      "declined_attempts": len(w.eco_declines), "settlement": getattr(w, "settlement_stats", {}),
                      "chargebacks": len(chargebacks), "chargeback_rate": round(len(chargebacks) / max(1, sum(1 for t in w.led.txns if t["payment_format"] == "card_purchase")), 4)}


def check_statements(w) -> dict:
    """Every statement must parse and reconcile: opening + entries == closing (to rounding)."""
    bad = 0
    for s in w.eco_statements:
        p = M.parse_camt053(s["body"]) if s["type"] == "camt.053" else M.parse_mt940(s["body"])
        tot = p["opening"] + sum(e["amount"] for e in p["entries"])
        tol = 0.011 * (len(p["entries"]) + 1) if s["currency"] not in ZERO_DEC else len(p["entries"]) + 1
        if abs(tot - p["closing"]) > tol or p["account"] != s["account_id"] or len(p["entries"]) != s["n_entries"]:
            bad += 1
    return {"statement_unreconciled": bad}
