"""Drill-down read models: country, bank, account, transaction, message. Entities are fully synthetic (reserved identifier ranges); labels are included because the
twin is a test environment, and every response says whether a field is ground truth (`label`, `scheme_id`) or derived/simulated."""
from __future__ import annotations

from collections import Counter, defaultdict

from . import views


def _ix(w) -> dict:
    ix = getattr(w, "_drill", None)
    if ix:
        return ix
    tx = {t["txn_id"]: t for t in w.led.txns}
    by_acct = defaultdict(list)
    for t in w.led.txns:
        by_acct[t["src_account"]].append(t["txn_id"])
        if t["dst_account"] != t["src_account"]:
            by_acct[t["dst_account"]].append(t["txn_id"])
    msgs = defaultdict(list)
    for m in w.eco_messages:
        msgs[m["txn_id"]].append(m)
    alerts_by_tx = defaultdict(list)
    for a in w.eco_reporting["alerts"]:
        for tid in a["txn_ids"].split(";"):
            alerts_by_tx[tid].append(a["alert_id"])
    ix = {"tx": tx, "by_acct": by_acct, "acct": {a["account_id"]: a for a in w.led.accounts}, "cust": {c["customer_id"]: c for c in w.led.customers},
          "kyc": {k["customer_id"]: k for k in w.eco_kyc}, "addr": {a["customer_id"]: a for a in w.eco_addr}, "rail": {r["txn_id"]: r for r in w.eco_rails},
          "msgs": msgs, "bank": {b["bic"]: b for b in w.eco_banks}, "bank_id": {b["bank_id"]: b for b in w.eco_banks},
          "scheme": {s["scheme_id"]: s for s in w.led.schemes}, "msg_by_id": {m["message_id"]: m for m in w.eco_messages},
          "inv_by_tx": {i["txn_id"]: i for i in w.eco_invoices}, "docs": {d["invoice_id"]: d for d in w.eco_trade_docs},
          "ret": {r["txn_id"]: r for r in w.eco_returns}, "cb": {c["txn_id"]: c for c in w.eco_chargebacks}, "alerts_by_tx": alerts_by_tx,
          "alert": {a["alert_id"]: a for a in w.eco_reporting["alerts"]}}
    w._drill = ix
    return ix


def country(w, iso2: str) -> dict | None:
    j = next((x for x in views.jurisdictions(w) if x["iso2"] == iso2), None)
    if not j:
        return None
    ix = _ix(w)
    banks = [b for b in w.eco_banks if b["country"] == iso2]
    rails, corr_out, corr_in = Counter(), Counter(), Counter()
    typ = Counter()
    for t in w.led.txns:
        if t["src_country"] == iso2 or t["dst_country"] == iso2:
            rails[ix["rail"][t["txn_id"]]["rail"]] += 1
            if t["label"]:
                typ[t["typology"]] += 1
            if t["src_country"] != t["dst_country"]:
                (corr_out if t["src_country"] == iso2 else corr_in)[t["dst_country"] if t["src_country"] == iso2 else t["src_country"]] += 1
    return {"jurisdiction": j, "banks": [{"bic": b["bic"], "bank_id": b["bank_id"], "size": b["size"], "iso20022_native": b["iso20022_native"]} for b in sorted(banks, key=lambda b: -b["size"])],
            "rails_used": dict(rails.most_common()), "top_outbound_partners": corr_out.most_common(8), "top_inbound_partners": corr_in.most_common(8),
            "illicit_typologies_touching": dict(typ.most_common())}


def bank(w, bic: str) -> dict | None:
    ix = _ix(w)
    b = ix["bank"].get(bic)
    if not b:
        return None
    accts = [a for a in w.led.accounts if a["bank_id"] == b["bank_id"]]
    ids = {a["account_id"] for a in accts}
    rails, n = Counter(), 0
    for t in w.led.txns:
        if t["src_account"] in ids or t["dst_account"] in ids:
            rails[ix["rail"][t["txn_id"]]["rail"]] += 1
            n += 1
    corr = [c for c in w.eco_corr if c["respondent_bic"] == bic or c["correspondent_bic"] == bic]
    return {"bank": b, "accounts": len(accts), "customers": len({a["customer_id"] for a in accts}), "transactions": n, "rails": dict(rails.most_common()), "correspondent_relationships": corr,
            "sample_accounts": [a["account_id"] for a in accts[:20]]}


def accounts(w, country=None, bank_id=None, segment=None, limit=50) -> list[dict]:
    out = []
    for a in w.led.accounts:
        if (country and a["country"] != country) or (bank_id and a["bank_id"] != bank_id) or (segment and a["segment"] != segment):
            continue
        out.append({"account_id": a["account_id"], "customer_id": a["customer_id"], "bank_id": a["bank_id"], "segment": a["segment"], "country": a["country"]})
        if len(out) >= limit:
            break
    return out


def account(w, aid: str, limit: int = 60) -> dict | None:
    ix = _ix(w)
    a = ix["acct"].get(aid)
    if not a:
        return None
    cid = a["customer_id"]
    tids = ix["by_acct"].get(aid, [])
    recent = sorted((ix["tx"][t] for t in tids), key=lambda t: t["ts"])[-limit:]
    schemes = sorted({ix["tx"][t]["scheme_id"] for t in tids if ix["tx"][t]["scheme_id"]})
    stm = [{k: s[k] for k in ("statement_id", "type", "currency", "from_date", "to_date", "opening_balance", "closing_balance", "n_entries")} for s in w.eco_statements if s["account_id"] == aid]
    cards = [c for c in w.eco_cards if c["account_id"] == aid]
    mand = [m for m in w.eco_mandates if m["debtor_account"] == aid or m["creditor_account"] == aid]
    return {"account": a, "bank": ix["bank_id"].get(a["bank_id"]), "customer": ix["cust"].get(cid), "kyc": ix["kyc"].get(cid), "address": ix["addr"].get(cid),
            "transactions": len(tids), "recent_transactions": [{**t, "rail": ix["rail"][t["txn_id"]]["rail"]} for t in recent], "schemes_involved": schemes,
            "statements": stm, "cards": cards, "mandates": mand,
            "ground_truth_fields": ["label", "scheme_id", "typology", "decoy_type"]}


def transaction(w, tid: str) -> dict | None:
    ix = _ix(w)
    t = ix["tx"].get(tid)
    if not t:
        return None
    inv = ix["inv_by_tx"].get(tid)
    sch = ix["scheme"].get(t["scheme_id"]) if t["scheme_id"] else None
    return {"transaction": t, "rail": ix["rail"].get(tid), "messages": [{k: v for k, v in m.items() if k != "body"} for m in ix["msgs"].get(tid, [])],
            "src_bank": ix["bank_id"].get(ix["acct"][t["src_account"]]["bank_id"]), "dst_bank": ix["bank_id"].get(ix["acct"][t["dst_account"]]["bank_id"]),
            "trade_invoice": inv, "trade_documents": ix["docs"].get(inv["invoice_id"]) if inv else None, "dd_return": ix["ret"].get(tid), "chargeback": ix["cb"].get(tid),
            "tm_alerts": [ix["alert"][a] for a in ix["alerts_by_tx"].get(tid, [])],
            "scheme": {k: v for k, v in sch.items() if k not in ("txn_ids",)} if sch else None}


def message(w, mid: str) -> dict | None:
    return _ix(w)["msg_by_id"].get(mid)


def messages_of(w, tid: str) -> list[dict]:
    return _ix(w)["msgs"].get(tid, [])
