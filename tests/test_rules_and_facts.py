"""REQ-M3, REQ-F1..F3: rule evaluation, rule store versioning, fact resolution with sublation."""
from datetime import datetime

import pytest

from nyaya_verify.core.facts import resolve_record
from nyaya_verify.core.model import Evidence
from nyaya_verify.core.rules import Condition


@pytest.mark.parametrize("op,value,fact,expected", [
    ("eq", True, True, True), ("ne", 1, 2, True), ("gt", 2, 5, True), ("gt", 2, 2, False),
    ("ge", 0.92, 0.92, True), ("lt", 3, 1, True), ("le", 1, 2, False),
    ("in", ["A", "B"], "B", True), ("in", ["A"], "C", False),
])
def test_condition_ops(op, value, fact, expected):
    assert Condition(attr="x", op=op, value=value).holds(fact) is expected


def test_condition_missing_fact_does_not_hold():
    assert Condition(attr="x", op="eq", value=1).holds(None) is False


def test_rule_store_versions_and_force(pack):
    store = pack.rule_store()
    assert store.get("DOB-NONMATCH", 2).priority == 2
    assert store.get("DOB-NONMATCH", 9) is None
    old = store.get("DOB-NONMATCH", 1)
    assert not old.in_force(datetime(2026, 6, 1))
    assert old.in_force(datetime(2025, 1, 1))
    assert len(store.in_force(datetime(2026, 6, 1))) == 4


def test_rule_satisfied_on_record(pack, case):
    record = resolve_record(case, pack)
    rule = pack.rule_store().get("DOB-NONMATCH", 2)
    assert rule.satisfied_by(record.values_for("C1"))


def test_record_prefers_higher_pramana_and_records_sublation(pack, case):
    case.evidence.append(Evidence(id="E9", subject="C1", pramana="anumana", source="model",
                                  facts={"dob_gap_years": 0}, observed_at=datetime(2026, 5, 31)))
    record = resolve_record(case, pack)
    assert record.value("C1", "dob_gap_years") == 5          # REQ-F1 pratyaksha beats anumana
    sub = record.sublated("C1", "dob_gap_years")
    assert sub and sub[0].evidence_id == "E9" and sub[0].sublated_by == "E1"   # REQ-F2


def test_record_tiebreak_latest_observation(pack, case):
    case.evidence.append(Evidence(id="E8", subject="C1", pramana="pratyaksha", source="kyc2",
                                  facts={"dob_gap_years": 7}, observed_at=datetime(2026, 5, 20)))
    assert resolve_record(case, pack).value("C1", "dob_gap_years") == 7


def test_mistimed_evidence_excluded(pack, case):
    case.evidence.append(Evidence(id="E7", subject="C1", pramana="pratyaksha", source="kyc",
                                  facts={"alias_evidence": True},
                                  observed_at=datetime(2026, 7, 1)))   # after decision
    case.evidence.append(Evidence(id="E6", subject="C1", pramana="pratyaksha", source="kyc",
                                  facts={"id_number_match": True}, observed_at=datetime(2024, 1, 1),
                                  valid_to=datetime(2025, 1, 1)))      # expired
    record = resolve_record(case, pack)
    assert record.value("C1", "alias_evidence") is False
    assert record.value("C1", "id_number_match") is False
    assert {m.evidence_id for m in record.mistimed} == {"E6", "E7"}   # REQ-F3


def test_evidence_lookup(case):
    assert case.evidence_by_id("E2").pramana == "upamana"
    assert case.evidence_by_id("nope") is None


def test_per_attribute_tolerance_does_not_mask_other_fields():
    from datetime import datetime

    from nyaya_verify.core.model import (
        Argument,
        Case,
        Entity,
        Evidence,
        Hetu,
        Nigamana,
        Pratijna,
        RuleRef,
    )
    from nyaya_verify.core.pack import DomainPack
    from nyaya_verify.core.verifier import Verifier
    pack = DomainPack.model_validate({
        "name": "t", "predicates": {"p": ["a", "b"]}, "decisions": {"p": {"a": "x", "b": "y"}},
        "pramana_precedence": ["pratyaksha", "shabda", "anumana", "upamana"],
        "attr_tolerances": {"amount": 0.01},
        "rules": [{"id": "R", "version": 1, "kind": "vyapti", "priority": 1, "effective_from": "2020-01-01",
                   "conclusion": {"predicate": "p", "value": "a"},
                   "when": {"all": [{"attr": "amount", "op": "gt", "value": 1}]}}]})
    t = datetime(2026, 1, 1)
    case = Case(id="c", domain="t", decision_time=t, entities=[Entity(id="E")],
                evidence=[Evidence(id="v", subject="E", pramana="pratyaksha", source="s",
                                   facts={"amount": 10.0, "score": 0.5}, observed_at=t)])

    def run(amount, score):
        arg = Argument(case_id="c", pratijna=Pratijna(subject="E", predicate="p", value="a"),
                       hetu=[Hetu(id="h1", subject="E", attr="amount", value=amount, evidence_refs=["v"]),
                             Hetu(id="h2", subject="E", attr="score", value=score, evidence_refs=["v"])],
                       udaharana=[RuleRef(rule_id="R", version=1)], nigamana=Nigamana(decision="x"))
        return Verifier(pack).verify(case, arg).verdict
    assert run(10.005, 0.5) == "accept"        # within the money tolerance
    assert run(10.0, 0.505) != "accept"        # the same slack does not apply to score
