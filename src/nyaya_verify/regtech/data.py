"""Loaders from a finsynth release directory into regtech types, plus training-row builders.

Release layout: screening/{customers,watchlist,alerts}.csv, aml/{accounts,transactions}.csv,
fraud/{cards,transactions}.csv. Labels never leave these loaders unless asked for.
"""
from __future__ import annotations

import csv
from collections import defaultdict
from pathlib import Path

from .aml import AMLMonitor, Txn
from .fraud import Event, FraudEngine
from .screening import Screener, WatchEntry


def default_release() -> Path:
    import os
    env = os.environ.get("NYAYA_FINSYNTH_DIR")
    return Path(env) if env else Path(__file__).parents[3] / "dataset" / "releases" / "v0.1-small"


def _csv(p: Path) -> list[dict]:
    with p.open() as f:
        return list(csv.DictReader(f))


# --------------------------------------------------------------------------- screening
def load_watchlist(root: Path) -> list[WatchEntry]:
    return [WatchEntry(w["watch_id"], f"{w['first']} {w['last']}".strip(), w["list_type"], w["dob"] or None,
                       w["country"] or None, [a for a in w["aliases"].replace("|", ",").split(",") if a.strip()],
                       w.get("source", "")) for w in _csv(root / "screening" / "watchlist.csv")]


def screening_training(root: Path | None = None, screener: Screener | None = None):
    """(rows, labels, meta) : one row per finsynth alert; label 1 = true match."""
    root = root or default_release()
    entries = load_watchlist(root)
    sc = screener or Screener(entries)
    cust = {c["customer_id"]: c for c in _csv(root / "screening" / "customers.csv")}
    rows, labels, meta = [], [], []
    for a in _csv(root / "screening" / "alerts.csv"):
        c, e = cust[a["customer_id"]], sc.entries[a["watch_id"]]
        rows.append(sc.pair_features(f"{c['first']} {c['last']}", e, c["dob"], c["country"]))
        labels.append(int(a["label"] == "true_match"))
        meta.append({"alert_id": a["alert_id"], "variant": a["variant"]})
    return rows, labels, meta


# --------------------------------------------------------------------------- AML
_FMT = {"cash_deposit": "cash_deposit", "cash_withdrawal": "cash_withdrawal"}


def load_aml(root: Path | None = None):
    """(txns, monthly_income by account, risky accounts = parties to any labelled laundering txn)."""
    root = root or default_release()
    r = root / "aml"
    income = {a["account_id"]: float(a["monthly_income"]) for a in _csv(r / "accounts.csv")}
    txns, risky = [], set()
    for x in _csv(r / "transactions.csv"):
        txns.append(Txn.from_dict({"id": x["txn_id"], "ts": x["ts"], "src": x["src_account"],
                                   "dst": x["dst_account"], "amount": x["amount"],
                                   "fmt": _FMT.get(x["payment_format"], x["payment_format"])}))
        if x["label"] == "1":
            risky.update((x["src_account"], x["dst_account"]))
    return txns, income, risky


def aml_training(root: Path | None = None, monitor: AMLMonitor | None = None):
    """Account-level rows (GFP-style features) with label = account is a party to a laundering txn.
    Account ids are not features."""
    mon = monitor or AMLMonitor()
    txns, income, risky = load_aml(root)
    tx = mon._prep(txns)
    alerts = mon.analyze(tx, income)
    by_acct: dict[str, set[str]] = defaultdict(set)
    for a in alerts:
        by_acct[a.account].add(a.scenario)
        for acc in a.details.get("accounts", []):
            by_acct[acc].add(a.scenario)
    ins, outs = defaultdict(list), defaultdict(list)
    for t in tx:
        ins[t.dst].append(t)
        outs[t.src].append(t)
    c = mon.cfg
    lo = c.report_threshold * (1 - c.structuring_band)
    rows, labels, ids = [], [], []
    for acct in sorted(set(ins) | set(outs)):
        i, o = ins.get(acct, []), outs.get(acct, [])
        tin, tout = sum(t.amount for t in i), sum(t.amount for t in o)
        cash = [t for t in i if t.fmt == "cash_deposit"]
        row = {"n_in": len(i), "n_out": len(o), "total_in": tin, "total_out": tout,
               "pass_ratio": min(tout / tin, 2.0) if tin else 0.0,
               "cash_in_share": sum(t.amount for t in cash) / tin if tin else 0.0,
               "near_threshold_cash": sum(1 for t in cash if lo <= t.amount < c.report_threshold),
               "distinct_senders": len({t.src for t in i}), "distinct_receivers": len({t.dst for t in o}),
               "max_in": max((t.amount for t in i), default=0.0),
               "income_ratio": tin / income[acct] if income.get(acct) else 0.0,
               **{f"rule_{s}": float(s in by_acct.get(acct, ())) for s in
                  ("structuring", "pass_through", "fan_in", "fan_out", "velocity", "round_trip",
                   "layering_chain", "profile_mismatch")}}
        rows.append({k: float(v) for k, v in row.items()})
        labels.append(int(acct in risky))
        ids.append(acct)
    return rows, labels, ids, alerts


# --------------------------------------------------------------------------- fraud
def load_fraud(root: Path | None = None):
    root = root or default_release()
    r = root / "fraud"
    avg = {c["card_id"]: float(c["avg_ticket"]) for c in _csv(r / "cards.csv")}
    evs, labels = [], {}
    for x in _csv(r / "transactions.csv"):
        evs.append(Event.from_dict({"id": x["txn_id"], "ts": x["ts"], "card": x["card_id"],
                                    "amount": x["amount"], "country": x["country"], "device": x["device_id"],
                                    "channel": x["channel"], "mcc": x["mcc"]}))
        labels[x["txn_id"]] = int(x["label"])
    return sorted(evs, key=lambda e: (e.ts, e.id)), avg, labels


def fraud_training(root: Path | None = None, engine: FraudEngine | None = None):
    eng = engine or FraudEngine()
    evs, avg, labels = load_fraud(root)
    hist: dict[str, list[Event]] = defaultdict(list)
    dev_cards: dict[str, set[str]] = defaultdict(set)
    rows, ys, ids = [], [], []
    for e in evs:
        rows.append(eng.features(e, hist[e.card], avg.get(e.card), dev_cards))
        ys.append(labels[e.id])
        ids.append(e.id)
        hist[e.card].append(e)
        dev_cards[e.device].add(e.card)
    return rows, ys, ids


# --------------------------------------------------------------------------- AML, case (scheme) level
def load_schemes(root: Path | None = None):
    """[(scheme dict, [Txn])] and per-format median amounts of the whole ledger (reference for outliers)."""
    import json
    import statistics
    root = root or default_release()
    txns, _, _ = load_aml(root)
    by_id = {t.id: t for t in txns}
    sch = [json.loads(line) for line in (root / "aml" / "schemes.jsonl").read_text().splitlines() if line.strip()]
    med = {f: statistics.median(t.amount for t in txns if t.fmt == f) for f in {t.fmt for t in txns}}
    return [(s, [by_id[i] for i in s["txn_ids"] if i in by_id]) for s in sch], med


def aml_case_training(root: Path | None = None, monitor: AMLMonitor | None = None):
    """Scheme-level rows: label 1 = laundering scheme, 0 = benign look-alike. Features are case features
    (counterparty diversity, regularity, recurring payees, cash share, ...)."""
    from .typology import case_features
    mon = monitor or AMLMonitor()
    pairs, med = load_schemes(root)
    rows = [case_features(t, ref_median=med) for _, t in pairs]
    return rows, [int(s["kind"] == "laundering") for s, _ in pairs], [s["typology"] for s, _ in pairs], med
