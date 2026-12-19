"""Formal arm: emission is checked everywhere; the kernel runs only where an antt build is configured."""
import os
from pathlib import Path

import pytest

from nyaya_verify.formal import AnttArm, emit_item, load_config
from nyaya_verify.formal.encode import Encoder, lst

CFG = load_config()
HAVE_ANTT = bool(CFG.antt_bin and Path(CFG.antt_bin).exists() and CFG.antt_lib and Path(CFG.antt_lib).is_dir())
needs_antt = pytest.mark.skipif(not HAVE_ANTT, reason="set ANTT_BIN and ANTT_LIB to run the kernel")


def test_lst_is_nested_cons():
    assert lst([]) == "nil"
    assert lst(["1", "2"]) == "(cons 1 (cons 2 nil))"


def test_emit_has_one_theorem_per_audit(case, gold, pack):
    text = emit_item(case, gold, pack, CFG.audits)
    for cls, fn in CFG.audits.items():
        assert f"thm_{cls} : {fn} C A ≡ true" in text
    assert "mk_cs" in text and "mk_ag" in text


def test_encoding_orders_match_python(case, gold, pack):
    enc = Encoder(case, gold, pack)
    assert enc.val(2) < enc.val(5) < enc.val(5.5)
    assert enc.val(False) != enc.val(True)
    assert enc.val("a") == enc.val("a") != enc.val("b")


def test_evidence_ids_encode_in_sorted_order(case, gold, pack):
    enc = Encoder(case, gold, pack)
    ids = [enc.sid("ev", e.id) for e in sorted(case.evidence, key=lambda e: e.id)]
    assert ids == sorted(ids)


def test_missing_binary_is_a_clear_error():
    with pytest.raises(FileNotFoundError):
        AnttArm(load_config(antt_bin="/no/such/antt", antt_lib="/tmp"))


@needs_antt
def test_gold_argument_passes_every_audit(case, gold, pack):
    v = AnttArm(CFG).check_many([("g", case, gold, pack)])["g"]
    assert v.error == "" and not v.flagged


@needs_antt
@pytest.mark.parametrize("mutate,audit", [
    (lambda a: setattr(a.pratijna, "subject", "GHOST"), "ashraya_asiddha"),
    (lambda a: a.udaharana.__setitem__(0, a.udaharana[0].model_copy(update={"version": 9})), "vyapyatva_asiddha"),
    (lambda a: a.udaharana.__setitem__(0, a.udaharana[0].model_copy(update={"version": 1})), "kalatita"),
    (lambda a: setattr(a.hetu[0], "value", 99), "svarupa_asiddha"),
])
def test_seeded_faults_are_refused_by_the_kernel(case, gold, pack, mutate, audit):
    bad = gold.model_copy(deep=True)
    mutate(bad)
    v = AnttArm(CFG).check_many([("b", case, bad, pack)])["b"]
    assert v.error == "" and audit in v.failed


@needs_antt
def test_batch_keeps_items_apart(case, gold, pack):
    bad = gold.model_copy(deep=True)
    bad.pratijna.subject = "GHOST"
    out = AnttArm(CFG).check_many([("g", case, gold, pack), ("b", case, bad, pack)])
    assert not out["g"].flagged and out["b"].flagged


@needs_antt
def test_antt_is_a_core_proof_arm_with_certificate(case, gold, pack):
    from nyaya_verify.core.proof import get_proof_arm
    arm = get_proof_arm("nyaya_verify.formal.proof:AnttProofArm")
    ok = arm.check(case, gold, pack)
    assert ok.valid is True and ok.certificate["module_sha256"] and ok.certificate["kernel_build"]
    bad = gold.model_copy(deep=True)
    bad.pratijna.subject = "GHOST"
    res = arm.check(case, bad, pack)
    assert res.valid is False and "ashraya_asiddha" in res.refs


@needs_antt
def test_typed_rebuttal_grounds_are_checked_against_the_record(case, gold, pack):
    from nyaya_verify.core.model import Rebuttal
    good, bad = gold.model_copy(deep=True), gold.model_copy(deep=True)
    good.rebuttals = [Rebuttal(rule_id="NAT-MISMATCH", ground="lower_priority", reason="weaker")]
    bad.rebuttals = [Rebuttal(rule_id="NAT-MISMATCH", ground="not_in_force", reason="retired")]
    out = AnttArm(CFG).check_many([("good", case, good, pack), ("bad", case, bad, pack)])
    assert not out["good"].flagged and "svarupa_asiddha" in out["bad"].failed


@needs_antt
def test_limiter_mismatch_is_refused(case, gold, pack):
    scoped = pack.model_copy(update={"attr_scopes": {"dob_gap_years": {"window": "30d"}}})
    ok, bad = case.model_copy(deep=True), case.model_copy(deep=True)
    ok.evidence[0].scope = {"window": "30d"}
    bad.evidence[0].scope = {"window": "7d"}
    out = AnttArm(CFG).check_many([("ok", ok, gold, scoped), ("bad", bad, gold, scoped)])
    assert not out["ok"].flagged and "svarupa_asiddha" in out["bad"].failed
