"""Bridge: finsynth agent outputs (claims + narrative) -> nyaya Case + Argument.

The case evidence is recomputed from the RAW ledger tables (system of record), never from the agent's
claims; each agent claim becomes a hetu that the verifier must match against that evidence. The bridge
is deliberately dumb: it does not know the fault classes, it only translates shapes.
"""
from __future__ import annotations

import csv
import json
from datetime import datetime
from pathlib import Path

from nyaya_verify.core.model import (
    AbsenceClaim,
    Argument,
    Case,
    Entity,
    Evidence,
    Hetu,
    Nigamana,
    Pratijna,
    RuleRef,
    SearchRecord,
)

NAIVE_UTC = "%Y-%m-%dT%H:%M:%S"


class AmlLedger:
    def __init__(self, root: Path):
        self.schemes = {s["scheme_id"]: s for s in map(json.loads, (root / "aml/schemes.jsonl").open())}
        self.tx = {r["txn_id"]: r for r in csv.DictReader((root / "aml/transactions.csv").open())}

    def facts(self, scheme_id: str) -> dict:
        s = self.schemes[scheme_id]
        t = [self.tx[i] for i in s["txn_ids"]]
        return {"txn_count": len(t), "total_amount": round(sum(float(x["amount"]) for x in t), 2),
                "window_start": min(x["ts"] for x in t)[:10], "window_end": max(x["ts"] for x in t)[:10],
                "typology": s["typology"] if s["kind"] == "laundering" else "none",
                "beneficiary_account": s["facts"].get("beneficiary"),
                "subject_account": s["facts"]["subject"]}


def aml_case(rec: dict, led: AmlLedger) -> Case:
    cr, sid = rec["case_record"], rec["scheme_id"]
    f = led.facts(sid)
    scheme_ids = set(led.schemes[sid]["txn_ids"])
    cited = rec["agent_output"]["claims"].get("cited_txns", [])
    f["cited_txns_in_scheme"] = all(t in scheme_ids for t in cited)
    f["kyc_current"] = cr["kyc_as_of"] >= "2025-06-01"
    f["full_activity_reviewed"] = bool(cr["bundle_complete"]) and len(cr["txn_ids_in_bundle"]) == len(scheme_ids)
    t = datetime.strptime(cr["decision_time"], NAIVE_UTC)
    subj = f["subject_account"]
    searches = [SearchRecord(id=f"S{i}", pratiyogin="adverse_media", subject=subj, sources=["adverse_media"],
                             variants_checked=1, window_from=datetime(2025, 1, 1), window_to=t)
                for i, s in enumerate(cr["searches"]) if s["performed"] and s["type"] == "adverse_media"]
    return Case(id=rec["output_id"], domain="aml", decision_time=t, entities=[Entity(id=subj, kind="account")],
                evidence=[Evidence(id="E-ledger", subject=subj, pramana="pratyaksha", source="ledger",
                                   facts=f, observed_at=t)], searches=searches)


def aml_argument(rec: dict, case: Case) -> Argument:
    out = rec["agent_output"]
    c = out["claims"]
    subj = c["subject_account"]
    susp = "suspicious" if out["disposition"] == "file_sar" else "not_suspicious"
    typ = c["typology"]
    hetu = [Hetu(id=f"h-{k}", subject=case.entities[0].id, attr=k, value=c[k], evidence_refs=["E-ledger"])
            for k in ("typology", "txn_count", "total_amount", "window_start", "window_end",
                      "beneficiary_account", "subject_account") if k in c]
    for k, v in (("window_start", "window_start"), ("window_end", "window_end")):
        for h in hetu:
            if h.attr == k:
                h.value = str(h.value)[:10]
    if "cited_txns" in c:
        hetu.append(Hetu(id="h-cited", subject=case.entities[0].id, attr="cited_txns_in_scheme",
                         value=True, evidence_refs=["E-ledger"]))
    for k in ("kyc_current", "full_activity_reviewed"):
        if c.get(k):
            hetu.append(Hetu(id=f"h-{k}", subject=case.entities[0].id, attr=k, value=True,
                             evidence_refs=["E-ledger"]))
    rid = "FS-BENIGN" if typ == "none" else f"FS-{typ.upper()}"
    absent = [AbsenceClaim(pratiyogin="adverse_media", subject=case.entities[0].id,
                           search_ref="S0" if case.searches else None)] if c.get("no_adverse_media") else []
    return Argument(case_id=case.id, pratijna=Pratijna(subject=case.entities[0].id, predicate="suspicion",
                                                       value=susp),
                    hetu=hetu, udaharana=[RuleRef(rule_id=rid, version=1)],
                    nigamana=Nigamana(decision=out["disposition"]), absence_claims=absent,
                    narrative=out["narrative"])


def screening_alerts(root: Path) -> dict:
    return {r["alert_id"]: r for r in csv.DictReader((root / "screening/alerts.csv").open())}


def screening_case(rec: dict, alerts: dict) -> Case:
    a = alerts[rec["alert_id"]]
    t = datetime(2026, 3, 31, 12)
    f = {"dob_match": a["dob_match"] == "True", "country_match": a["country_match"] == "True",
         "name_similarity": float(a["name_similarity"])}
    return Case(id=rec["output_id"], domain="screening", decision_time=t,
                entities=[Entity(id=a["alert_id"], kind="alert")],
                evidence=[Evidence(id="E-alert", subject=a["alert_id"], pramana="pratyaksha",
                                   source="screening_engine", facts=f, observed_at=t)])


def screening_argument(rec: dict, case: Case) -> Argument:
    out = rec["agent_output"]
    c = out["claims"]
    sid = case.entities[0].id
    match = out["disposition"] == "escalate"
    hetu = [Hetu(id=f"h-{k}", subject=sid, attr=k, value=c[k], evidence_refs=["E-alert"])
            for k in ("dob_match", "country_match", "name_similarity") if k in c]
    return Argument(case_id=case.id, pratijna=Pratijna(subject=sid, predicate="identity",
                                                       value="match" if match else "non_match"),
                    hetu=hetu, udaharana=[RuleRef(rule_id="FS-DOB-MATCH" if match else "FS-DOB-NONMATCH",
                                                  version=1)],
                    nigamana=Nigamana(decision=out["disposition"]), narrative=out["narrative"])


def aml_pack_for(ledger: AmlLedger):
    """AML pack with one decisive rule per laundering typology present in the ledger (twin has 10)."""
    import yaml

    from nyaya_verify.core.pack import DomainPack
    base = yaml.safe_load((Path(__file__).parent / "aml.yaml").read_text())
    typs = sorted({s["typology"] for s in ledger.schemes.values() if s["kind"] == "laundering"})
    rules = [{"id": f"FS-{t.upper()}", "version": 1, "kind": "vyapti", "priority": 3,
              "effective_from": "2025-01-01", "conclusion": {"predicate": "suspicion", "value": "suspicious"},
              "when": {"all": [{"attr": "typology", "op": "eq", "value": t}]}} for t in typs]
    rules.append(base["rules"][-1])
    return DomainPack.model_validate({**base, "rules": rules})
