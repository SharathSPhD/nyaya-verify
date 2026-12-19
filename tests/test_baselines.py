"""The generic rule-trace comparator (review C1) is independent of the detectors."""
import itertools

from nyaya_verify.evaluation.baselines import BASELINES, rule_trace
from tests.test_adversarial import ID_MATCH, PACK, SCR_RIVAL, mk_arg


def test_rule_trace_accepts_gold_and_flags_review_attacks():
    gold = mk_arg("match", [("id_number_match", True)], ["SCR-ID-MATCH"], "block_and_report")
    assert not rule_trace(ID_MATCH, gold, PACK)
    assert rule_trace(ID_MATCH, mk_arg("non_match", [], [], "clear"), PACK)           # A1
    junk = mk_arg("non_match", [("name_similarity", 0.7)], ["SCR-NAME-WEAK"], "clear")
    assert rule_trace(SCR_RIVAL, junk, PACK)                                           # B0/B2


def test_rule_trace_registered():
    assert {"format_only", "outcome_recheck", "rule_trace"} <= set(BASELINES)
