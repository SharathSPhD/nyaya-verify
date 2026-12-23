"""REQ-V1..V4, REQ-D11: routing, tiering, trace."""
from nyaya_verify.core.model import RuleRef
from nyaya_verify.core.verifier import Verifier, VerifierConfig


def test_routing_most_severe_wins(pack, case, gold):
    gold.udaharana = [RuleRef(rule_id="MADE-UP", version=1)]    # vyapyatva -> repair
    gold.nigamana.decision = "escalate_true_match"              # viruddha -> reject
    t = Verifier(pack, VerifierConfig()).verify(case, gold)
    assert t.verdict == "reject"


def test_routing_is_config(pack, case, gold):
    gold.udaharana = [RuleRef(rule_id="MADE-UP", version=1)]
    cfg = VerifierConfig(routing={"vyapyatva_asiddha": "escalate"})
    assert Verifier(pack, cfg).verify(case, gold).verdict == "escalate"


def test_detectors_selectable(pack, case, gold):
    gold.udaharana = [RuleRef(rule_id="MADE-UP", version=1)]
    cfg = VerifierConfig(tier1=["ashraya_asiddha"], tier2=[], unread_text="pass")   # else the made-up id is held
    assert Verifier(pack, cfg).verify(case, gold).verdict == "accept"


def test_tier2_gate(pack, case, gold):
    cfg = VerifierConfig(tier2_risk_tiers=["high"])
    v = Verifier(pack, cfg)
    assert "tarka" not in v.verify(case, gold).detectors_run
    case.risk_tier = "high"
    assert "tarka" in v.verify(case, gold).detectors_run


def test_trace_contents(pack, case, gold):
    t = Verifier(pack, VerifierConfig()).verify(case, gold)
    assert t.config_hash and t.case_id == "c1" and "svarupa_asiddha" in t.detectors_run
    assert isinstance(t.to_dict(), dict)
