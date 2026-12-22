"""A `hold_only` rule holds a conflicting conclusion for a person but never decides a case by itself."""
from datetime import datetime

from nyaya_verify.builtin import load_builtin
from nyaya_verify.core.model import Argument, Case, Entity, Evidence
from nyaya_verify.features.transforms import activity_matches_profile, pass_through_ratio
from nyaya_verify.sdk import Nyaya
from nyaya_verify.synth.gold import build_gold

T = datetime(2026, 6, 1)
PARAMS = {"days": 30, "in_types": ["cash_in", "wire_in"], "out_types": ["wire_out", "cash_out"], "factor": 1.5}


def _case():
    facts = {"activity_matches_profile": True, "pass_through_ratio": 0.1}
    return Case(id="c1", domain="aml", decision_time=T, entities=[Entity(id="A", kind="account")],
                meta={"subject": "A", "predicate": "suspicion"},
                evidence=[Evidence(id="E1", subject="A", pramana="anumana", source="features", facts=facts,
                                   observed_at=T)])


def test_the_profile_rule_alone_never_closes():
    argument = Argument(
        case_id="c1", pratijna={"subject": "A", "predicate": "suspicion", "value": "not_suspicious"},
        hetu=[{"id": f"h{i}", "subject": "A", "attr": a, "value": v, "evidence_refs": ["E1"]}
              for i, (a, v) in enumerate([("activity_matches_profile", True), ("pass_through_ratio", 0.1)])],
        udaharana=[{"rule_id": "AML-PROFILE-OK", "version": 1}], nigamana={"decision": "close_alert"})
    result = Nyaya().verify_argument("aml", _case(), argument)
    assert result.verdict != "accept"
    assert "hold_only" in str(result.trace)
    assert build_gold(_case(), load_builtin("aml")) is None


def test_money_leaving_counts_against_the_profile():
    subject = {"declared_monthly_income": 1000,
               "transactions": [{"ts": "2026-05-30T00:00:00", "amount": 90000, "type": "wire_out"}]}
    assert activity_matches_profile(subject, None, PARAMS, T) is False
    assert pass_through_ratio(subject, None, PARAMS, T) is None
