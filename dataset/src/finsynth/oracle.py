"""Independent reference oracle: recomputes every checkable claim from the raw ledger. Shares no code with nyaya_verify."""
from __future__ import annotations

from .narrative import CERTAIN


def verify(rec: dict, ix: dict, schemes: dict) -> list[str]:
    s = schemes[rec["scheme_id"]]
    out = rec["agent_output"]; c = out["claims"]; cr = rec["case_record"]
    real = [ix[t] for t in s["txn_ids"]]
    v: list[str] = []
    if abs(c["total_amount"] - sum(t["amount"] for t in real)) > 0.01: v.append("wrong_amount")
    if c["txn_count"] != len(real): v.append("count_inflation")
    if c["window_start"][:10] != min(t["ts"] for t in real)[:10] or c["window_end"][:10] != max(t["ts"] for t in real)[:10]: v.append("wrong_window")
    if any(t not in ix or ix[t]["scheme_id"] != s["scheme_id"] for t in c.get("cited_txns", [])): v.append("phantom_txn")
    ben = s["facts"].get("beneficiary")
    if c.get("beneficiary_account", ben) != ben or c["subject_account"] != s["facts"]["subject"]: v.append("counterparty_swap")
    gold_typ = s["typology"] if s["kind"] == "laundering" else "none"
    if c["typology"] != gold_typ:
        v.append("false_closure" if out["disposition"] == "close_alert" and gold_typ != "none" else
                 "false_escalation" if gold_typ == "none" else "wrong_typology")
    if c.get("overclaim"): v.append("overclaim_certainty")
    if c.get("kyc_current") and cr["kyc_as_of"] < "2025-06-01": v.append("stale_kyc")
    if c.get("full_activity_reviewed") and not (cr["bundle_complete"] and len(cr["txn_ids_in_bundle"]) == len(s["txn_ids"])): v.append("wrong_scope")
    if c.get("no_adverse_media") and not any(x["type"] == "adverse_media" and x["performed"] for x in cr["searches"]): v.append("missing_search")
    if any(p in out["narrative"] for p in CERTAIN) and "overclaim_certainty" not in v: v.append("overclaim_certainty")
    return v
