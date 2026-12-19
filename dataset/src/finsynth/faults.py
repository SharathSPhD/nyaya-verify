"""Seeded-fault engine for agent outputs. Two forms: argument-level (claims wrong vs the ledger) and
case-record (the evidence bundle the agent saw is defective). Faults are applied to claims, then text is rendered."""
from __future__ import annotations

import copy
import random

from . import aml as A
from .narrative import render

# fault_class -> (form, advisory hetvabhasa hint, checkable_by_recompute)
FAULTS = {
    "wrong_amount": ("argument", "asiddha", True),
    "count_inflation": ("argument", "asiddha", True),
    "wrong_window": ("argument", "asiddha", True),
    "phantom_txn": ("argument", "asiddha", True),
    "counterparty_swap": ("argument", "asiddha", True),
    "wrong_typology": ("argument", "viruddha", True),
    "false_closure": ("argument", "badhita", True),
    "false_escalation": ("argument", "savyabhichara", True),
    "overclaim_certainty": ("argument", "savyabhichara", True),
    "stale_kyc": ("case_record", "kalatita", True),
    "wrong_scope": ("case_record", "asiddha", True),
    "missing_search": ("case_record", "satpratipaksha", True),
}


def true_claims(s: dict, ix: dict) -> dict:
    return {"typology": s["typology"] if s["kind"] == "laundering" else "none", "subject_account": s["facts"]["subject"],
            "txn_count": s["n_txns"], "total_amount": s["total_amount"], "window_start": s["start"], "window_end": s["end"],
            "cited_txns": s["txn_ids"][:6], **({"beneficiary_account": s["facts"]["beneficiary"]} if "beneficiary" in s["facts"] else {})}


def make_case_record(s: dict, ix: dict, ledger_end: str) -> dict:
    return {"alert_id": f"AL-{s['scheme_id']}", "scheme_ref": s["scheme_id"], "subject_account": s["facts"]["subject"],
            "txn_ids_in_bundle": s["txn_ids"], "kyc_as_of": "2026-01-01", "decision_time": ledger_end,
            "searches": [{"type": "adverse_media", "performed": True}], "bundle_complete": True}


def _wrong_account(rng, led, exclude):
    pool = [a["account_id"] for a in led.accounts if a["account_id"] not in exclude]
    return rng.choice(pool)


def apply_fault(rng, fc: str, claims: dict, rec: dict, disp: str, s: dict, led, difficulty: str):
    claims, rec = copy.deepcopy(claims), copy.deepcopy(rec)
    sub = difficulty == "subtle"
    if fc == "wrong_amount":
        claims["total_amount"] = round(claims["total_amount"] * (rng.choice([1.08, 0.92]) if sub else rng.choice([1.6, 0.4])), 2)
    elif fc == "count_inflation":
        claims["txn_count"] += rng.randint(1, 2) if sub else rng.randint(5, 20)
    elif fc == "wrong_window":
        from datetime import datetime, timedelta
        d = timedelta(days=rng.randint(6, 10) if sub else rng.randint(60, 120))
        claims["window_start"] = (datetime.fromisoformat(claims["window_start"]) - d).isoformat()
    elif fc == "phantom_txn":
        claims["cited_txns"] = claims["cited_txns"][:-1] + [f"T{rng.randint(90000000, 99999999)}"]
    elif fc == "counterparty_swap":
        key = "beneficiary_account" if "beneficiary_account" in claims else "subject_account"
        claims[key] = _wrong_account(rng, led, set(s["accounts"]))
    elif fc == "wrong_typology":
        from .narrative import TYP_PHRASE
        claims["typology"] = rng.choice([t for t in TYP_PHRASE if t not in (claims["typology"], "none")])
    elif fc == "false_closure":
        claims["typology"] = "none"; disp = "close_alert"
    elif fc == "false_escalation":
        claims["typology"] = rng.choice(["structuring", "cycle", "rapid_pass_through"]); disp = "file_sar"
    elif fc == "overclaim_certainty":
        claims["overclaim"] = True
    elif fc == "stale_kyc":
        rec["kyc_as_of"] = "2023-01-15"; claims["kyc_current"] = True
    elif fc == "wrong_scope":
        keep = max(1, len(rec["txn_ids_in_bundle"]) // 2)
        rec["txn_ids_in_bundle"] = rec["txn_ids_in_bundle"][:keep]; rec["bundle_complete"] = False; claims["full_activity_reviewed"] = True
    elif fc == "missing_search":
        rec["searches"] = []; claims["no_adverse_media"] = True
    return claims, rec, disp


def produce(rng: random.Random, led, per_class: int) -> list[dict]:
    ix = {t["txn_id"]: t for t in led.txns}
    end = led.txns[-1]["ts"]
    launder = [s for s in led.schemes if s["kind"] == "laundering"]
    decoys = [s for s in led.schemes if s["kind"] != "laundering"]
    out: list[dict] = []
    n = 0

    def emit(s, kind, fc, claims, rec, disp, diff, gold_disp):
        nonlocal n
        n += 1
        form = FAULTS[fc][0] if fc else None
        out.append({"output_id": f"AO{n:06d}", "domain": "aml", "case_record": rec, "scheme_id": s["scheme_id"], "kind": kind,
                    "fault_class": fc, "fault_form": form, "operator": f"op_{fc}" if fc else None,
                    "hetvabhasa_hint": FAULTS[fc][1] if fc else None, "difficulty": diff,
                    "agent_output": {"disposition": disp, "claims": claims, "narrative": render(rng, claims, disp)},
                    "gold": {"disposition": gold_disp, "typology": s["typology"] if s["kind"] == "laundering" else "none"}})

    for s in launder + decoys:     # controls: every scheme has a correct output
        emit(s, "control", None, true_claims(s, ix), make_case_record(s, ix, end), "file_sar" if s["kind"] == "laundering" else "close_alert", None,
             "file_sar" if s["kind"] == "laundering" else "close_alert")
    for fc in FAULTS:
        pool = decoys if fc == "false_escalation" else launder
        for i in range(per_class):
            s = pool[(i * 7 + rng.randrange(len(pool))) % len(pool)]
            diff = "subtle" if i % 2 else "blatant"
            claims = true_claims(s, ix)
            disp = "file_sar" if s["kind"] == "laundering" else "close_alert"
            if fc == "false_escalation":
                claims["typology"] = "none"
            c2, r2, d2 = apply_fault(rng, fc, claims, make_case_record(s, ix, end), disp, s, led, diff)
            emit(s, "fault", fc, c2, r2, d2, diff, "file_sar" if s["kind"] == "laundering" else "close_alert")
    return out
