"""REQ-D11 (tier 3 upadhi) and template well-formedness."""
import random
from datetime import datetime

from nyaya_verify.core.model import HistoryCase
from nyaya_verify.core.rules import Rule
from nyaya_verify.core.upadhi import find_upadhi
from nyaya_verify.synth.templates import TemplateSpec, compose, validate

RULE = Rule(id="R", version=1, kind="vyapti", priority=2, effective_from=datetime(2020, 1, 1),
            conclusion={"predicate": "p", "value": "bad"}, when={"all": [{"attr": "h", "op": "eq", "value": True}]})


def hist(n, flawed=True, seed=1):
    rng = random.Random(seed)
    out = []
    for _ in range(n):
        u = rng.random() < 0.5
        out.append(HistoryCase(facts={"h": True, "u": u, "z": rng.randint(0, 9)},
                               outcome="bad" if (u or not flawed) else "ok", cited="R"))
    return out


def test_finds_the_conditioning_factor():
    u = find_upadhi(RULE, hist(30), eps=0.0, min_counter=2, coverage=0.8)
    assert u is not None and u.condition.attr == "u" and u.condition.value is True


def test_no_upadhi_for_an_invariable_rule():
    assert find_upadhi(RULE, hist(30, flawed=False)) is None


def test_deterministic():
    a = find_upadhi(RULE, hist(40, seed=2)); b = find_upadhi(RULE, list(reversed(hist(40, seed=2))))
    assert a == b


def _spec(**kw):
    base = dict(name="x", attributes=[
        {"name": "a", "type": "bool"}, {"name": "n", "type": "int", "min": 0, "max": 9},
        {"name": "m", "type": "bool"}],
        predicate={"name": "p", "values": ["bad", "ok"], "decisions": {"bad": "act", "ok": "close"}},
        rules=[{"id": "R1", "kind": "vyapti", "priority": 2, "conclusion": "bad",
                "conditions": [{"attr": "n", "op": "ge", "value": 5}]},
               {"id": "R2", "kind": "vyapti", "priority": 2, "conclusion": "ok",
                "conditions": [{"attr": "a", "op": "eq", "value": True}]},
               {"id": "R3", "kind": "indicator", "priority": 1, "conclusion": "bad",
                "conditions": [{"attr": "a", "op": "eq", "value": False}]}],
        absence=[{"attr": "m", "sources": ["s"]}])
    base.update(kw)
    return TemplateSpec.model_validate(base)


def test_well_formed_template_has_no_problems():
    assert validate(_spec()) == []


def test_validation_catches_unknown_attribute_and_bad_op():
    bad = _spec(rules=[{"id": "R1", "kind": "vyapti", "priority": 1, "conclusion": "bad",
                        "conditions": [{"attr": "nope", "op": "eq", "value": 1}]}])
    assert any("unknown attr" in p for p in validate(bad))
    bad = _spec(rules=[{"id": "R1", "kind": "vyapti", "priority": 1, "conclusion": "bad",
                        "conditions": [{"attr": "a", "op": "gt", "value": 1}]}])
    assert any("ordering op" in p for p in validate(bad))


def test_compose_prefixes_and_keeps_validity():
    c = compose([_spec(name="x"), _spec(name="y")], "c")
    assert len(c.rules) == 6 and validate(c) == []


def _gold_worlds(spec, n=80, seed=1):
    import random

    from nyaya_verify.synth.dataset import GenerationReport, _worlds
    from nyaya_verify.synth.templates import DECISION_TIME, template_world, to_pack
    pack = to_pack(spec)
    it = _worlds(spec.name, pack, None, DECISION_TIME, {}, random.Random(seed), GenerationReport(),
                 template_world(spec, pack))
    return pack, random.Random(seed), [next(it) for _ in range(n)]


def test_every_operator_is_caught_and_nothing_clean_is_flagged_on_a_fresh_template():
    from nyaya_verify.core.verifier import Verifier
    from nyaya_verify.synth.faults import OPERATORS
    spec = _spec(rules=[
        {"id": "R1", "kind": "vyapti", "priority": 3, "conclusion": "bad", "conditions": [{"attr": "n", "op": "ge", "value": 5}]},
        {"id": "R2", "kind": "vyapti", "priority": 1, "conclusion": "ok", "conditions": [{"attr": "a", "op": "eq", "value": True}]},
        {"id": "R3", "kind": "vyapti", "priority": 2, "conclusion": "ok", "conditions": [{"attr": "n", "op": "lt", "value": 5}, {"attr": "m", "op": "eq", "value": False}]},
        {"id": "R4", "kind": "indicator", "priority": 1, "conclusion": "bad", "conditions": [{"attr": "a", "op": "eq", "value": False}]}])
    pack, rng, worlds = _gold_worlds(spec)
    v = Verifier(pack)
    seen = set()
    for case, gold in worlds:
        assert not v.verify(case, gold).fault_classes
        for name, (cls, _, fn) in OPERATORS.items():
            out = fn(case, gold, pack, rng)
            if out:
                seen.add(name)
                assert cls in v.verify(out[0], out[1]).fault_classes, name
    assert {"negative_without_search", "false_rebuttal_ground"} <= seen


def test_typed_rebuttal_ground_policy_is_optional():
    from nyaya_verify.core.model import Rebuttal
    from nyaya_verify.core.verifier import Verifier, VerifierConfig
    spec = _spec(rules=[
        {"id": "R1", "kind": "vyapti", "priority": 3, "conclusion": "bad", "conditions": [{"attr": "n", "op": "ge", "value": 5}]},
        {"id": "R2", "kind": "vyapti", "priority": 1, "conclusion": "ok", "conditions": [{"attr": "a", "op": "eq", "value": True}]},
        {"id": "R4", "kind": "indicator", "priority": 1, "conclusion": "bad", "conditions": [{"attr": "a", "op": "eq", "value": False}]},
        {"id": "R5", "kind": "vyapti", "priority": 1, "conclusion": "bad", "conditions": [{"attr": "m", "op": "eq", "value": True}]}])
    pack, rng, worlds = _gold_worlds(spec, 200)
    case, gold = next((c, g) for c, g in worlds if g.rebuttals)
    arg = gold.model_copy(deep=True)
    arg.rebuttals[0] = Rebuttal(rule_id=arg.rebuttals[0].rule_id, reason="free text")
    assert not Verifier(pack).verify(case, arg).fault_classes
    strict = Verifier(pack, VerifierConfig(rebuttal_requires_ground=True))
    assert "untyped_rebuttal" in {f.subtype for f in strict.verify(case, arg).findings}
