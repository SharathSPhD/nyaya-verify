"""Adversarial regression suite: the counterexamples from review/ADVERSARIAL_REVIEW.md (A1-A3).

Each test fails on the pre-fix verifier. Cases use the shipped screening pack.
"""
from datetime import datetime
from pathlib import Path

import pytest

from nyaya_verify.core.model import (
    Argument,
    Case,
    Entity,
    Evidence,
    Hetu,
    Nigamana,
    Pratijna,
    Rebuttal,
    RuleRef,
)
from nyaya_verify.core.pack import DomainPack
from nyaya_verify.core.verifier import Verifier, VerifierConfig

# These fixtures were written against the earlier rules: the any-date screening pack plus its old weak-name rule, without the
# record recompute (their cases carry no records).
_BASE = DomainPack.from_yaml(Path(__file__).parent / "fixtures/screening_any_date.yaml").model_dump()
_WEAK = {"id": "SCR-NAME-WEAK", "version": 1, "kind": "vyapti", "priority": 2, "effective_from": "2020-01-01",
         "conclusion": {"predicate": "identity", "value": "non_match"},
         "when": {"all": [{"attr": "name_similarity", "op": "lt", "value": 0.80}]}}
PACK = DomainPack.model_validate({**_BASE, "rules": [*_BASE["rules"], _WEAK], "recompute_to_clear": []})
T = datetime(2026, 6, 1, 12)


def mk_case(*evs):
    ev = [Evidence(id=f"E{i}", subject="C1", pramana=p, source="s", facts=f,
                   observed_at=datetime(2026, 5, 1)) for i, (p, f) in enumerate(evs)]
    return Case(id="c", domain="screening", decision_time=T, entities=[Entity(id="C1")],
                evidence=ev, meta={"subject": "C1", "predicate": "identity"})


def mk_arg(thesis, hetu, rules, decision, rebut=()):
    return Argument(
        case_id="c", pratijna=Pratijna(subject="C1", predicate="identity", value=thesis),
        hetu=[Hetu(id=f"h{i}", subject="C1", attr=a, value=v, evidence_refs=["E0"])
              for i, (a, v) in enumerate(hetu)],
        udaharana=[RuleRef(rule_id=r, version=1) for r in rules],
        nigamana=Nigamana(decision=decision),
        rebuttals=[Rebuttal(rule_id=r, reason=why) for r, why in rebut])


def faults(arg, case, **cfg):
    t = Verifier(PACK, VerifierConfig(**cfg)).verify(case, arg)
    return t.fault_classes, t


ID_MATCH = mk_case(("pratyaksha", {"id_number_match": True, "name_similarity": 0.3}))
SCR_RIVAL = mk_case(("pratyaksha", {"name_similarity": 0.7, "alias_evidence": True,
                                    "dob_gap_years": 0.5}))


def test_a0_gold_stays_clean():
    f, t = faults(mk_arg("match", [("id_number_match", True)], ["SCR-ID-MATCH"],
                         "block_and_report"), ID_MATCH)
    assert f == set() and t.verdict == "accept"


def test_a1_empty_argument_with_wrong_decision_is_not_accepted():
    f, t = faults(mk_arg("non_match", [], [], "clear"), ID_MATCH)
    assert f and t.verdict != "accept"


def test_a2_bogus_but_true_reasons_without_rule_not_accepted():
    f, t = faults(mk_arg("non_match", [("name_similarity", 0.3)], [], "clear"), ID_MATCH)
    assert f and t.verdict != "accept"


def test_d0_unsupported_thesis_with_no_rule_holding():
    c = mk_case(("pratyaksha", {"name_similarity": 0.85, "dob_gap_years": 3}))
    f, t = faults(mk_arg("match", [("name_similarity", 0.85)], [], "block_and_report"), c)
    assert f and t.verdict != "accept"


def test_escalation_without_support_is_allowed():
    f, t = faults(mk_arg("non_match", [], [], "escalate_l2"), ID_MATCH)
    assert "savyabhichara" not in f


def test_b1_decoy_unsatisfied_high_priority_citation_does_not_hide_rival():
    arg = mk_arg("non_match", [("name_similarity", 0.7)],
                 ["SCR-NAME-WEAK", "SCR-ID-MISMATCH"], "clear")
    f, _ = faults(arg, SCR_RIVAL)
    assert "satpratipaksha" in f           # priority bar computed over rules that hold
    assert "savyabhichara" in f            # the decoy citation is itself a fault


def test_b2_junk_rebuttal_does_not_clear_equal_priority_rival():
    arg = mk_arg("non_match", [("name_similarity", 0.7)], ["SCR-NAME-WEAK"], "clear",
                 rebut=[("SCR-ALIAS-MATCH", "x")])
    f, _ = faults(arg, SCR_RIVAL)
    assert "satpratipaksha" in f


def test_b2_legacy_policy_reproduces_the_hole():
    arg = mk_arg("non_match", [("name_similarity", 0.7)], ["SCR-NAME-WEAK"], "clear",
                 rebut=[("SCR-ALIAS-MATCH", "x")])
    f, _ = faults(arg, SCR_RIVAL, rebuttal_policy="name_only")
    assert "satpratipaksha" not in f


def test_equal_priority_conflict_resolved_by_escalation_is_clean():
    arg = mk_arg("non_match", [("name_similarity", 0.7)], ["SCR-NAME-WEAK"], "escalate_l2")
    f, t = faults(arg, SCR_RIVAL)
    assert "satpratipaksha" not in f


def test_lower_priority_rival_needs_no_rebuttal():
    c = mk_case(("pratyaksha", {"id_number_match": True, "nationality_match": False}))
    f, _ = faults(mk_arg("match", [("id_number_match", True)], ["SCR-ID-MATCH"],
                         "block_and_report"), c)
    assert f == set()


@pytest.mark.parametrize("order", [0, 1])
def test_a3_evidence_ties_are_order_independent_and_explicit(order):
    e0 = Evidence(id="E0", subject="C1", pramana="pratyaksha", source="s",
                  facts={"id_number_match": True}, observed_at=datetime(2026, 5, 1))
    e1 = Evidence(id="E1", subject="C1", pramana="pratyaksha", source="s",
                  facts={"id_number_match": False, "alias_evidence": False},
                  observed_at=datetime(2026, 5, 1))
    evs = [e0, e1][::1 if order == 0 else -1]
    c = Case(id="c", domain="screening", decision_time=T, entities=[Entity(id="C1")],
             evidence=evs, meta={"subject": "C1", "predicate": "identity"})
    f, t = faults(mk_arg("match", [("id_number_match", True)], ["SCR-ID-MATCH"],
                         "block_and_report"), c)
    assert "svarupa_asiddha" in f
    assert any(x.subtype == "tied_evidence" for x in t.findings)
    assert t.contested


def test_verdict_identical_under_every_evidence_permutation():
    import itertools
    evs = [Evidence(id=f"E{i}", subject="C1", pramana="pratyaksha", source="s",
                    facts={"id_number_match": bool(i % 2), "alias_evidence": False},
                    observed_at=datetime(2026, 5, 1)) for i in range(4)]
    seen = set()
    for perm in itertools.permutations(evs):
        c = Case(id="c", domain="screening", decision_time=T, entities=[Entity(id="C1")],
                 evidence=list(perm), meta={"subject": "C1", "predicate": "identity"})
        a = mk_arg("match", [("id_number_match", True)], ["SCR-ID-MATCH"], "block_and_report")
        t = Verifier(PACK).verify(c, a)
        seen.add((t.verdict, tuple(sorted((f.hetvabhasa, f.subtype) for f in t.findings))))
    assert len(seen) == 1


def test_a6_numeric_tolerance_is_config_not_constant():
    c = mk_case(("pratyaksha", {"name_similarity": 0.9199, "dob_gap_years": 0.5}))
    a = mk_arg("match", [("name_similarity", 0.92), ("dob_gap_years", 0.5)],
               ["SCR-NAME-DOB-MATCH"], "block_and_report")
    strict, _ = faults(a, c)
    loose, _ = faults(a, c, rel_tol=1e-3)
    assert "svarupa_asiddha" in strict and "svarupa_asiddha" not in loose
