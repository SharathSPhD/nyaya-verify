"""REQ-D1..D12: one test (or more) per hetvabhasa detector, each against the tiny gold."""
from datetime import datetime

import pytest

from nyaya_verify.core.model import AbsenceClaim, Evidence, Hetu, Rebuttal, RuleRef
from nyaya_verify.core.verifier import Verifier, VerifierConfig


@pytest.fixture
def verifier(pack):
    return Verifier(pack, VerifierConfig())


def classes(trace):
    return {f.hetvabhasa for f in trace.findings if f.severity == "fault"}


def test_gold_is_clean(verifier, case, gold):                       # REQ-D12
    t = verifier.verify(case, gold)
    assert classes(t) == set() and t.verdict == "accept"


def test_ashraya_asiddha_unknown_subject(verifier, case, gold):      # REQ-D1
    gold.pratijna.subject = "GHOST"
    assert "ashraya_asiddha" in classes(verifier.verify(case, gold))


def test_svarupa_asiddha_fabricated_value(verifier, case, gold):     # REQ-D2
    gold.hetu[0].value = 3
    assert "svarupa_asiddha" in classes(verifier.verify(case, gold))


def test_svarupa_asiddha_missing_or_foreign_ref(verifier, case, gold):
    gold.hetu[0].evidence_refs = []
    assert "svarupa_asiddha" in classes(verifier.verify(case, gold))
    gold.hetu[0].evidence_refs = ["E404"]
    assert "svarupa_asiddha" in classes(verifier.verify(case, gold))


def test_svarupa_asiddha_value_not_in_cited_evidence(verifier, case, gold):
    gold.hetu[0].evidence_refs = ["E2"]          # E2 says nothing about dob
    assert "svarupa_asiddha" in classes(verifier.verify(case, gold))


def test_vyapyatva_asiddha_unknown_rule(verifier, case, gold):       # REQ-D3
    gold.udaharana = [RuleRef(rule_id="MADE-UP", version=1)]
    assert "vyapyatva_asiddha" in classes(verifier.verify(case, gold))


def test_kalatita_retired_rule(verifier, case, gold):                # REQ-D4
    gold.udaharana = [RuleRef(rule_id="DOB-NONMATCH", version=1)]
    gold.hetu = gold.hetu[:1]
    assert "kalatita" in classes(verifier.verify(case, gold))


def test_kalatita_mistimed_evidence(verifier, case, gold):
    case.evidence.append(Evidence(id="E5", subject="C1", pramana="pratyaksha", source="kyc_old",
                                  facts={"dob_gap_years": 5}, observed_at=datetime(2023, 1, 1),
                                  valid_to=datetime(2024, 1, 1)))
    gold.hetu[0].evidence_refs = ["E5"]
    assert "kalatita" in classes(verifier.verify(case, gold))


def test_badhita_sublated_fact(verifier, case, gold):                # REQ-D5
    case.evidence.append(Evidence(id="E9", subject="C1", pramana="anumana", source="model",
                                  facts={"dob_gap_years": 9}, observed_at=datetime(2026, 5, 31)))
    gold.hetu[0].value = 9
    gold.hetu[0].evidence_refs = ["E9"]
    assert "badhita" in classes(verifier.verify(case, gold))


def test_badhita_higher_priority_defeater(verifier, case, gold):
    case.evidence[0].facts["id_number_match"] = True        # ID-MATCH (prio 3) fires
    assert "badhita" in classes(verifier.verify(case, gold))


def test_viruddha_rule_proves_opposite(verifier, case, gold):        # REQ-D6
    gold.udaharana = [RuleRef(rule_id="NAME-STRONG", version=1)]
    assert "viruddha" in classes(verifier.verify(case, gold))


def test_viruddha_decision_contradicts_thesis(verifier, case, gold):
    gold.nigamana.decision = "escalate_true_match"
    assert "viruddha" in classes(verifier.verify(case, gold))


def test_savyabhichara_indicator_only(verifier, case, gold):         # REQ-D7
    gold.udaharana = [RuleRef(rule_id="NAT-MISMATCH", version=1)]
    gold.hetu = [Hetu(id="h3", subject="C1", attr="nationality_match", value=False,
                      evidence_refs=["E3"])]
    assert "savyabhichara" in classes(verifier.verify(case, gold))


def test_savyabhichara_incomplete_hetu(verifier, case, gold):
    gold.hetu = gold.hetu[:1]                    # alias condition left unstated
    assert "savyabhichara" in classes(verifier.verify(case, gold))


def test_savyabhichara_hetu_fails_condition(verifier, case, gold):
    case.evidence[0].facts["dob_gap_years"] = 2
    gold.hetu[0].value = 2                        # true, but not > 2
    assert "savyabhichara" in classes(verifier.verify(case, gold))


def test_indicator_alongside_vyapti_is_fine(verifier, case, gold):
    gold.udaharana.append(RuleRef(rule_id="NAT-MISMATCH", version=1))
    gold.hetu.append(Hetu(id="h3", subject="C1", attr="nationality_match", value=False,
                          evidence_refs=["E3"]))
    assert classes(verifier.verify(case, gold)) == set()


def _tie_world(pack, case, gold):
    """Two equal-priority rules (NAME-STRONG: match, NAME-HI: non_match) both hold on the record."""
    from nyaya_verify.core.rules import Rule
    pack.rules.append(Rule.model_validate({
        "id": "NAME-HI", "version": 1, "kind": "vyapti", "priority": 2,
        "effective_from": "2020-01-01", "conclusion": {"predicate": "identity", "value": "non_match"},
        "when": {"all": [{"attr": "name_similarity", "op": "ge", "value": 0.9}]}}))
    case.evidence[1].facts["name_similarity"] = 0.95
    case.evidence.append(Evidence(id="E4", subject="C1", pramana="pratyaksha", source="kyc",
                                  facts={"dob_gap_years": 1}, observed_at=datetime(2026, 5, 2)))
    gold.udaharana = [RuleRef(rule_id="NAME-HI", version=1)]
    gold.hetu = [Hetu(id="h1", subject="C1", attr="name_similarity", value=0.95,
                      evidence_refs=["E2"])]
    return Verifier(pack, VerifierConfig())


def test_satpratipaksha_unrebutted_equal_counter(pack, case, gold):   # REQ-D8
    v = _tie_world(pack, case, gold)
    assert "satpratipaksha" in classes(v.verify(case, gold))


def test_satpratipaksha_not_silenced_by_rebuttal_text(pack, case, gold):   # review B2
    v = _tie_world(pack, case, gold)
    gold.rebuttals = [Rebuttal(rule_id="NAME-STRONG", reason="analyst note")]
    assert "satpratipaksha" in classes(v.verify(case, gold))


def test_satpratipaksha_resolved_by_escalation(pack, case, gold):
    v = _tie_world(pack, case, gold)
    gold.nigamana.decision = pack.escalate_decision
    assert "satpratipaksha" not in classes(v.verify(case, gold))


def test_anupalabdhi_missing_search(verifier, case, gold):           # REQ-D9
    gold.absence_claims = [AbsenceClaim(pratiyogin="other_list_hits", subject="C1")]
    assert "anupalabdhi" in classes(verifier.verify(case, gold))


def test_anupalabdhi_inadequate_search(verifier, case, gold):
    case.searches[0].sources = ["UN"]
    assert "anupalabdhi" in classes(verifier.verify(case, gold))
    case.searches[0].sources = ["UN", "OFAC"]
    case.searches[0].variants_checked = 1
    assert "anupalabdhi" in classes(verifier.verify(case, gold))


def test_anupalabdhi_short_window(verifier, case, gold):
    case.searches[0].window_from = datetime(2026, 5, 25)
    assert "anupalabdhi" in classes(verifier.verify(case, gold))


def test_tarka_warns_on_redundant_hetu(pack, case, gold):            # REQ-D10
    v = Verifier(pack, VerifierConfig(tier2_always=True))
    gold.hetu.append(Hetu(id="h9", subject="C1", attr="name_similarity", value=0.88,
                          evidence_refs=["E2"]))
    t = v.verify(case, gold)
    assert classes(t) == set()
    assert any(f.hetvabhasa == "tarka" and f.severity == "warning" for f in t.findings)


def test_anupalabdhi_claim_without_adequacy_standard_is_a_fault(verifier, case, gold):   # REQ-D9
    """An absence claim the pack has no standard for cannot be established; it must not pass."""
    gold.absence_claims = [AbsenceClaim(pratiyogin="prior_alerts", subject="C1", search_ref="S1")]
    tr = verifier.verify(case, gold)
    assert "anupalabdhi" in classes(tr)
    assert any(f.subtype == "no_adequacy_standard" and f.severity == "fault" for f in tr.findings)
