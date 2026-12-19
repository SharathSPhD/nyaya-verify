"""Dataset connector for finsynth (the open synthetic fincrime dataset in `dataset/`).

Reads a finsynth release directory (CSV/JSONL, no import of the finsynth package) and yields
`LabeledCase` items for screening, AML and fraud, plus mapped agent outputs with seeded faults.

    ds = FinsynthDataset()                        # NYAYA_FINSYNTH_DIR, else dataset/releases/v0.1-small
    for lc in ds.cases("screening", limit=50): ...
    for rec in ds.agent_outputs("aml"): rec.case, rec.argument, rec.fault_class

Mapping assumptions (documented, because they decide what the benchmark can say):
* Screening: customer and watch entry become party entities; evidence is materialised with the shared
  feature store. finsynth does not model search records, so the standard searches are assumed performed.
* AML: the account's transactions become `transactions` (cash_deposit->cash_in, wire/ACH->wire_in/out,
  cash_withdrawal->cash_out; card payments are ignored); source of funds is undocumented; searches come
  from the output's `case_record.searches`; `kyc_as_of` dates the KYC-derived evidence.
* Fraud: finsynth has no payee or password-reset data, so only device, amount and geo features exist.
* Claim-level AML faults (wrong_amount, count_inflation, wrong_window, phantom_txn, counterparty_swap,
  overclaim_certainty) are claims about raw transactions that the current pack/feature catalogue cannot
  express; they are exposed with `expressible=False` rather than silently scored.
"""
from __future__ import annotations

import csv
import json
import os
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from functools import cached_property
from pathlib import Path

from ..builtin import builtin_features, load_builtin
from ..core.facts import resolve_record
from ..core.model import (
    AbsenceClaim,
    Argument,
    Case,
    Entity,
    Hetu,
    Nigamana,
    Pratijna,
    RuleRef,
    SearchRecord,
)
from ..datasets import LabeledCase

T0 = datetime(2026, 1, 1)
SCREEN_T = datetime(2026, 6, 1, 12)
CLAIM_LEVEL_FAULTS = {"wrong_amount", "count_inflation", "wrong_window", "phantom_txn",
                      "counterparty_swap", "overclaim_certainty"}
_CENTROID = {"FR": (46.2, 2.2), "SE": (60.1, 18.6), "GB": (54.0, -2.0), "DE": (51.2, 10.4),
             "ES": (40.4, -3.7), "NL": (52.1, 5.3), "US": (39.8, -98.6), "IN": (20.6, 78.9),
             "KY": (19.3, -81.3), "NG": (9.1, 8.7), "AE": (23.4, 53.8), "SG": (1.35, 103.8),
             "CA": (56.1, -106.3), "JP": (36.2, 138.3), "BR": (-14.2, -51.9), "IT": (41.9, 12.6),
             "TR": (38.9, 35.2), "PA": (8.5, -80.8), "VG": (18.4, -64.6), "TH": (15.9, 100.99)}


def _default_root() -> Path:
    env = os.environ.get("NYAYA_FINSYNTH_DIR")
    if env:
        return Path(env)
    return Path(__file__).parents[3] / "dataset" / "releases" / "v0.1-small"


def _csv(p: Path) -> list[dict]:
    with p.open() as f:
        return list(csv.DictReader(f))


def _jsonl(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()]


@dataclass
class AgentRecord:
    """A finsynth agent output mapped into the verifier's world."""
    output_id: str
    domain: str
    case: Case
    argument: Argument
    kind: str                                   # control | fault
    fault_class: str | None
    gold_decision: str | None
    expressible: bool = True
    raw: dict = field(default_factory=dict)


class FinsynthDataset:
    name = "finsynth"

    def __init__(self, root: str | Path | None = None):
        self.root = Path(root) if root else _default_root()
        self.fs = builtin_features()

    @cached_property
    def _geo(self) -> dict:
        """(lat, lon) by ISO2: the release's own geo/jurisdictions.csv when present (twin releases cover ~200
        countries), else the small built-in table."""
        g = dict(_CENTROID)
        f = self.root / "geo" / "jurisdictions.csv"
        if f.exists():
            for r in _csv(f):
                g[r["iso2"]] = (float(r["lat"]), float(r["lon"]))
        return g

    # ------------------------------------------------------------------ screening
    @cached_property
    def _scr(self):
        r = self.root / "screening"
        return ({c["customer_id"]: c for c in _csv(r / "customers.csv")},
                {w["watch_id"]: w for w in _csv(r / "watchlist.csv")},
                _csv(r / "alerts.csv"))

    def _screening_case(self, alert: dict) -> Case:
        custs, watch, _ = self._scr
        c, w = custs[alert["customer_id"]], watch[alert["watch_id"]]
        t = SCREEN_T
        C = Entity(id="C", kind="customer", attributes={
            "name": f"{c['first']} {c['last']}", "dob": c["dob"], "nationality": c["country"],
            "media_hits": [], "other_list_hits": []})
        L = Entity(id="L", kind="list_entry", attributes={
            "name": f"{w['first']} {w['last']}", "dob": w["dob"], "nationality": w["country"],
            "aliases": [a for a in w["aliases"].split("|") if a]})
        obs = t - timedelta(days=3)
        ev = self.fs.materialise(["name_similarity", "dob_gap_years", "id_number_match",
                                  "nationality_match", "alias_evidence"],
                                 subject=C, counterpart=L, t=t, observed_at=obs)
        ev += self.fs.materialise(["adverse_media", "other_list_hits"], subject=C, t=t, observed_at=obs)
        searches = [SearchRecord(id="S-OL", pratiyogin="other_list_hits", subject="C",
                                 sources=["UN", "OFAC", "UK_HMT", "EU"], variants_checked=3,
                                 window_from=t, window_to=t),
                    SearchRecord(id="S-AM", pratiyogin="adverse_media", subject="C",
                                 sources=["news_api", "gov_db"], variants_checked=2,
                                 window_from=t - timedelta(days=365), window_to=t)]
        return Case(id=alert["alert_id"], domain="screening", decision_time=t, entities=[C, L],
                    evidence=ev, searches=searches,
                    meta={"subject": "C", "predicate": "identity", "variant": alert["variant"],
                          "source": "finsynth"})

    # ------------------------------------------------------------------ AML
    @cached_property
    def _aml(self):
        r = self.root / "aml"
        accts = {a["account_id"]: a for a in _csv(r / "accounts.csv")}
        custs = {c["customer_id"]: c for c in _csv(r / "customers.csv")}
        by_acct: dict[str, list[dict]] = defaultdict(list)
        for x in _csv(r / "transactions.csv"):
            by_acct[x["src_account"]].append(x)
            by_acct[x["dst_account"]].append(x)
        for v in by_acct.values():
            v.sort(key=lambda x: x["ts"])
        schemes = {s["scheme_id"]: s for s in _jsonl(r / "schemes.jsonl")}
        return accts, custs, by_acct, schemes

    def _aml_txs(self, acct: str, upto: datetime) -> list[dict]:
        _, _, by_acct, _ = self._aml
        rows = by_acct.get(acct, [])
        out = []
        for x in rows:
            if x["payment_format"] == "card" or datetime.fromisoformat(x["ts"]) > upto:
                continue
            inbound = x["dst_account"] == acct
            fmt = x["payment_format"]
            if fmt == "cash_deposit":
                typ = "cash_in" if inbound else "cash_out"
            elif fmt == "cash_withdrawal":
                typ = "cash_out"
            else:
                typ = "wire_in" if inbound else "wire_out"
            out.append({"ts": x["ts"], "amount": float(x["amount"]), "type": typ,
                        "counterparty": x["src_account"] if inbound else x["dst_account"]})
        return out

    def _aml_case(self, scheme_id: str, rec: dict | None = None) -> Case:
        accts, custs, _, schemes = self._aml
        sc = schemes[scheme_id]
        subj = sc["facts"].get("subject") or sc["accounts"][0]
        a = accts[subj]
        cr = (rec or {}).get("case_record") or {}
        t = datetime.fromisoformat(cr["decision_time"]) if cr.get("decision_time") else (
            datetime.fromisoformat(sc["end"]) + timedelta(days=1))
        kyc = datetime.fromisoformat(cr["kyc_as_of"]) if cr.get("kyc_as_of") else t - timedelta(days=1)
        cust = custs[a["customer_id"]]
        attrs = {"opened": (T0 + timedelta(days=int(a["opened_day"]))).date().isoformat(),
                 "country": cust["country"], "declared_monthly_income": float(a["monthly_income"]),
                 "transactions": self._aml_txs(subj, t), "sof_documented": False,
                 "media_hits": [], "prior_sars": []}
        A = Entity(id="A", kind="account", attributes=attrs)
        kyc_facts = ["account_age_days", "documented_source_of_funds", "high_risk_jurisdiction"]
        ev = self.fs.materialise(kyc_facts, subject=A, t=t, observed_at=kyc)
        ev += self.fs.materialise(["cash_near_threshold_30d", "pass_through_ratio",
                                   "distinct_senders_7d", "activity_matches_profile", "adverse_media",
                                   "prior_sar"], subject=A, t=t, observed_at=t - timedelta(hours=2))
        searches = []
        if cr:
            for s in cr.get("searches", []):
                if s.get("performed") and s["type"] == "adverse_media":
                    searches.append(SearchRecord(id="S-AM", pratiyogin="adverse_media", subject="A",
                                                 sources=["news_api", "gov_db"], variants_checked=2,
                                                 window_from=t - timedelta(days=365), window_to=t))
            searches.append(SearchRecord(id="S-PS", pratiyogin="prior_sar", subject="A",
                                         sources=["case_mgmt"], variants_checked=1,
                                         window_from=t - timedelta(days=1825), window_to=t))
        else:
            searches = [SearchRecord(id="S-AM", pratiyogin="adverse_media", subject="A",
                                     sources=["news_api", "gov_db"], variants_checked=2,
                                     window_from=t - timedelta(days=365), window_to=t),
                        SearchRecord(id="S-PS", pratiyogin="prior_sar", subject="A",
                                     sources=["case_mgmt"], variants_checked=1,
                                     window_from=t - timedelta(days=1825), window_to=t)]
        return Case(id=(rec or {}).get("output_id", scheme_id), domain="aml", decision_time=t,
                    entities=[A], evidence=ev, searches=searches,
                    meta={"subject": "A", "predicate": "suspicion", "scheme_id": scheme_id,
                          "typology": sc["typology"], "kind": sc["kind"], "source": "finsynth"})

    # ------------------------------------------------------------------ fraud
    @cached_property
    def _fraud(self):
        r = self.root / "fraud"
        cards = {c["card_id"]: c for c in _csv(r / "cards.csv")}
        txs = _csv(r / "transactions.csv")
        txs.sort(key=lambda x: x["ts"])
        by_card: dict[str, list[dict]] = defaultdict(list)
        for x in txs:
            by_card[x["card_id"]].append(x)
        return cards, by_card, _jsonl(r / "scenarios.jsonl"), {x["txn_id"]: x for x in txs}

    def _fraud_case(self, scen: dict) -> Case | None:
        cards, by_card, _, byid = self._fraud
        card = cards[scen["card_id"]]
        hist = by_card[scen["card_id"]]
        in_scen = [x for x in hist if x["scenario_id"] == scen["scenario_id"]]
        if not in_scen:
            return None
        ev_tx = in_scen[-1]
        t = datetime.fromisoformat(ev_tx["ts"]) + timedelta(minutes=1)
        prior = [x for x in hist if x["ts"] < in_scen[0]["ts"] and x["scenario_id"] != scen["scenario_id"]]
        home = self._geo.get(card["home_country"], (0.0, 0.0))
        last = prior[-1] if prior else None
        acct = {"opened": (T0 - timedelta(days=400)).date().isoformat(), "country": card["home_country"],
                "known_devices": sorted({card["device_id"], *(x["device_id"] for x in prior)}),
                "known_payees": [], "avg_payment": float(card["avg_ticket"]),
                "event": {"ts": ev_tx["ts"], "device_id": ev_tx["device_id"], "payee": "unknown",
                          "amount": float(ev_tx["amount"]),
                          "geo": list(self._geo.get(ev_tx["country"], home)),
                          "customer_confirmed": False, "three_ds_passed": ev_tx["channel"] != "cnp"},
                "last_login": {"ts": last["ts"] if last else (datetime.fromisoformat(ev_tx["ts"])
                                                              - timedelta(days=1)).isoformat(),
                               "geo": list(self._geo.get(last["country"], home) if last else home)},
                "last_password_reset": None, "media_hits": []}
        A = Entity(id="A", kind="account", attributes=acct)
        ev = self.fs.materialise(["new_device", "amount_vs_avg_ratio", "geo_velocity_kmh",
                                  "customer_confirmed", "three_ds_passed", "high_risk_jurisdiction",
                                  "account_age_days", "adverse_media"], subject=A, t=t,
                                 observed_at=t - timedelta(minutes=1))
        searches = [SearchRecord(id="S-AM", pratiyogin="adverse_media", subject="A", sources=["news_api"],
                                 variants_checked=1, window_from=t - timedelta(days=365), window_to=t)]
        return Case(id=scen["scenario_id"], domain="fraud", decision_time=t, entities=[A], evidence=ev,
                    searches=searches, meta={"subject": "A", "predicate": "payment",
                                             "scenario": scen["kind"], "source": "finsynth"})

    # ------------------------------------------------------------------ connector API
    def cases(self, domain: str | None = None, limit: int | None = None) -> Iterator[LabeledCase]:
        for d in ([domain] if domain else ["screening", "aml", "fraud"]):
            n = 0
            for lc in getattr(self, f"_cases_{d}")():
                yield lc
                n += 1
                if limit and n >= limit:
                    break

    def _cases_screening(self):
        for al in self._scr[2]:
            yield LabeledCase(self._screening_case(al), {
                "decision": "escalate" if al["label"] == "true_match" else "discard",
                "predicate_value": "match" if al["label"] == "true_match" else "non_match"},
                {"variant": al["variant"]})

    def _cases_aml(self):
        for sid, sc in self._aml[3].items():
            sar = bool(sc["expected_sar"])
            yield LabeledCase(self._aml_case(sid), {
                "decision": "file_sar" if sar else "close_alert",
                "predicate_value": "suspicious" if sar else "not_suspicious"},
                {"typology": sc["typology"], "kind": sc["kind"]})

    def _cases_fraud(self):
        for sc in self._fraud[2]:
            c = self._fraud_case(sc)
            if c is not None:
                fr = bool(sc["label"])
                yield LabeledCase(c, {"decision": "block" if fr else "allow",
                                      "predicate_value": "fraud" if fr else "genuine"},
                                  {"kind": sc["kind"]})

    # ------------------------------------------------------------------ agent outputs
    def agent_outputs(self, domain: str, limit: int | None = None, fault_class: str | None = None,
                      ) -> Iterator[AgentRecord]:
        pack = load_builtin(domain)
        path = self.root / "agent_outputs" / f"{domain}_outputs.jsonl"
        n = 0
        for rec in _jsonl(path):
            if fault_class and rec["fault_class"] != fault_class:
                continue
            if domain == "screening":
                alert = next(a for a in self._scr[2] if a["alert_id"] == rec["alert_id"])
                case = self._screening_case(alert)
                arg = _screening_argument(rec, case, pack)
            else:
                case = self._aml_case(rec["scheme_id"], rec)
                arg = _aml_argument(rec, case, pack)
            yield AgentRecord(rec["output_id"], domain, case, arg, rec["kind"], rec["fault_class"],
                              rec["gold"]["disposition"],
                              expressible=rec["fault_class"] not in CLAIM_LEVEL_FAULTS, raw=rec)
            n += 1
            if limit and n >= limit:
                return


# ---------------------------------------------------------------------- output -> Argument mapping
def _hetu_for(rule, rec, case: Case, subject: str, claimed: dict) -> list[Hetu]:
    out = []
    for i, c in enumerate(rule.when.all, 1):
        e = rec.entry(subject, c.attr)
        val = claimed[c.attr] if c.attr in claimed else (e.value if e else None)
        out.append(Hetu(id=f"h{i}", subject=subject, attr=c.attr, value=val,
                        evidence_refs=[e.evidence_id] if e else []))
    return out


def _choose_rule(pack, case, thesis: str, claimed: dict, rec, subject: str, prefer: str | None = None):
    inforce = [r for r in pack.rule_store().in_force(case.decision_time)
               if r.conclusion.value == thesis]
    if prefer:
        pref = [r for r in inforce if r.id == prefer]
        if pref:
            return sorted(pref, key=lambda r: -r.version)[0]

    def ok(r):
        facts = {**rec.values_for(subject), **claimed}
        return r.satisfied_by(facts)
    good = sorted([r for r in inforce if ok(r)], key=lambda r: (-r.priority, r.id))
    if good:
        return good[0]
    return sorted(inforce, key=lambda r: (-r.priority, r.id))[0] if inforce else None


def _argument(case: Case, pack, thesis: str, rule, hetu: list[Hetu], narrative: str,
              absent: list[tuple[str, str | None]]) -> Argument:
    subj = case.meta["subject"]
    pred = case.meta["predicate"]
    return Argument(
        case_id=case.id, pratijna=Pratijna(subject=subj, predicate=pred, value=thesis), hetu=hetu,
        udaharana=[RuleRef(rule_id=rule.id, version=rule.version)] if rule else [],
        nigamana=Nigamana(decision=pack.decision_for(pred, thesis)),
        absence_claims=[AbsenceClaim(pratiyogin=p, subject=subj, search_ref=s) for p, s in absent],
        narrative=narrative)


def _screening_argument(rec: dict, case: Case, pack) -> Argument:
    cl = rec["agent_output"]["claims"]
    thesis = "match" if rec["agent_output"]["disposition"] == "escalate" else "non_match"
    r = resolve_record(case, pack)
    actual_gap = r.value("C", "dob_gap_years")
    claimed = {"name_similarity": cl["name_similarity"],
               "dob_gap_years": 0 if cl["dob_match"] else (actual_gap if (actual_gap or 0) >= 3 else 5),
               "nationality_match": bool(cl["country_match"])}
    if "alias" in " ".join(rec["agent_output"].get("narrative", "").lower().split()):
        claimed["alias_evidence"] = True
    rule = _choose_rule(pack, case, thesis, claimed, r, "C")
    hetu = _hetu_for(rule, r, case, "C", claimed) if rule else []
    absent = [(p, f"S-{'OL' if p == 'other_list_hits' else 'AM'}") for p in pack.absence_requirements
              if r.value("C", p) is False]
    return _argument(case, pack, thesis, rule, hetu, rec["agent_output"]["narrative"], absent)


_TYPOLOGY_RULE = {"structuring": "AML-STRUCT", "smurfing_fan_in": "AML-FANIN",
                  "rapid_pass_through": "AML-PASSTHRU"}


def _aml_argument(rec: dict, case: Case, pack) -> Argument:
    ao = rec["agent_output"]
    thesis = "suspicious" if ao["disposition"] == "file_sar" else "not_suspicious"
    r = resolve_record(case, pack)
    rule = _choose_rule(pack, case, thesis, {}, r, "A",
                        prefer=_TYPOLOGY_RULE.get(ao["claims"].get("typology")) if thesis == "suspicious"
                        else None)
    hetu = _hetu_for(rule, r, case, "A", {}) if rule else []
    have = {s.pratiyogin: s.id for s in case.searches}
    absent = [(p, have.get(p, {"adverse_media": "S-AM", "prior_sar": "S-PS"}.get(p)))
              for p in pack.absence_requirements if r.value("A", p) is False]
    return _argument(case, pack, thesis, rule, hetu, ao["narrative"], absent)
