"""Gaps #16 (stale evidence) and #17 (unknown risk tier fails closed)."""
from datetime import datetime

from tests.helpers import make, plat

OLD = datetime(2019, 1, 1)


def _verify(case, gold, domain="aml"):
    return plat()._verifiers[domain].verify(case, gold)


def test_stale_evidence_is_kalatita_and_repairs():
    case, gold = make("aml", 3)
    for e in case.evidence:
        e.observed_at = OLD
        e.valid_to = None
    v = _verify(case, gold)
    assert ("kalatita", "stale_evidence") in {(f.hetvabhasa, f.subtype) for f in v.findings}
    assert v.verdict == "repair"


def test_fresh_evidence_not_flagged():
    case, gold = make("aml", 3)
    assert not any(f.subtype == "stale_evidence" for f in _verify(case, gold).findings)


def test_unknown_tier_fails_closed():
    case, gold = make("aml", 3)
    case.risk_tier = "weird"
    assert any(f.subtype == "unknown_risk_tier" for f in _verify(case, gold).findings)


def test_free_text_without_claim_escalates_not_raises():
    from nyaya_verify.sdk import Nyaya
    case, _ = make("aml", 3)
    v = Nyaya().verify("aml", case, "Looked fine to me, probably ok.", adapter="narrative")
    assert v.verdict == "escalate"
    assert v.trace.findings[0].subtype == "unextractable_claim"


def test_overclaimed_certainty_flagged_and_plain_prose_not():
    case, gold = make("aml", 3)
    assert not any(f.subtype == "unwarranted_certainty" for f in _verify(case, gold).findings)
    gold.narrative += " This is confirmed proceeds of crime."
    v = _verify(case, gold)
    assert any(f.subtype == "unwarranted_certainty" for f in v.findings)
    assert v.verdict != "accept"
