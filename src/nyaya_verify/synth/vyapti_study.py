"""Rule-base-level faults: a vyapti that is over-general (hidden upadhi), with outcome history.

A hidden truth overrides the written policy for one rule R: R's conclusion really holds only when a
condition U (on an attribute R does not mention) is true. The written policy, and any agent that
applies it faithfully, never mentions U. A rule-trace therefore accepts every such argument. Only a
check that tests the vyapti against outcome history can see the flaw. Labels come from the hidden
truth, not from any verifier.
"""
from __future__ import annotations

import random
from dataclasses import dataclass

from ..core.facts import resolve_record
from ..core.model import Argument, Case, HistoryCase
from ..core.pack import DomainPack
from ..core.rules import Condition, Rule
from .gold import build_gold
from .templates import DECISION_TIME, TemplateSpec, template_world


@dataclass
class StudyItem:
    kind: str                      # fault | control
    sub: str                       # upadhi_unmet | upadhi_met | other_rule
    case: Case
    argument: Argument
    cited: str


@dataclass
class Study:
    template: str
    pack: DomainPack
    rule: Rule
    upadhi: Condition
    history: list[HistoryCase]
    items: list[StudyItem]


def pick_upadhi(spec: TemplateSpec, rule: Rule, rng: random.Random) -> Condition | None:
    attrs = [a for a in spec.attributes if a.name not in rule.condition_attrs()
             and a.name not in {x.attr for x in spec.absence}]
    if not attrs:
        return None
    a = rng.choice(attrs)
    if a.type == "bool":
        return Condition(attr=a.name, op="eq", value=rng.random() < 0.5)
    if a.type == "enum":
        return Condition(attr=a.name, op="eq", value=rng.choice(a.values))
    t = a.min + (a.max - a.min) * rng.uniform(0.3, 0.7)
    t = int(t) if a.type == "int" else round(t, 2)
    return Condition(attr=a.name, op=rng.choice(["ge", "le"]), value=t)


def _gold_citing(spec, pack, rule, overrides, rng, tries=60):
    for _ in range(tries):
        w = template_world(spec, pack, force=rule, overrides=overrides)
        case = w(rng, f"{spec.name}-h{rng.randrange(10**9)}", None, DECISION_TIME, {})
        gold = build_gold(case, pack)
        if gold and gold.udaharana[0].rule_id == rule.id and gold.udaharana[0].version == rule.version:
            return case, gold
    return None


def _opposite(pack: DomainPack, pred: str, v: str) -> str:
    return pack.opposite(pred, v)


def _case_to_history(case: Case, pack: DomainPack, gold: Argument, outcome: str, cited: str
                     ) -> HistoryCase:
    facts = resolve_record(case, pack).values_for("S")
    return HistoryCase(facts=dict(facts), outcome=outcome, cited=cited)


def build_study(spec: TemplateSpec, pack: DomainPack, seed: int, n_fire: int = 20,
                noise: float = 0.0, n_items: int = 8, n_controls_other: int = 2,
                p_upadhi_true: float = 0.5) -> Study | None:
    rng = random.Random(f"{seed}:{spec.name}")
    live = [r for r in pack.rules if r.kind == "vyapti" and r.in_force(DECISION_TIME)]
    rng.shuffle(live)
    chosen = None
    for R in live:
        U = pick_upadhi(spec, R, rng)
        if U is None:
            continue
        probe = _gold_citing(spec, pack, R, None, rng)
        if probe:
            chosen = (R, U)
            break
    if chosen is None:
        return None
    R, U = chosen
    others = [r for r in live if r is not R][:2]
    pred = spec.predicate.name

    def u_override(want: bool):
        # attribute value that makes U true / false
        a = spec.attr(U.attr)
        if a.type == "bool":
            return {U.attr: U.value if want else (not U.value)}
        if a.type == "enum":
            return {U.attr: U.value if want else rng.choice([v for v in a.values if v != U.value])}
        from ..synth.faults import satisfying_value
        if want:
            return {U.attr: satisfying_value(U, rng)}
        neg = Condition(attr=U.attr, op={"ge": "lt", "le": "gt"}[U.op], value=U.value)
        return {U.attr: satisfying_value(neg, rng)}

    def flip(y):  # label noise
        return _opposite(pack, pred, y) if rng.random() < noise else y

    history: list[HistoryCase] = []
    for _ in range(n_fire):                    # adjudicated under R: truth depends on U
        want = rng.random() < p_upadhi_true
        got = _gold_citing(spec, pack, R, u_override(want), rng)
        if not got:
            continue
        case, gold = got
        y = gold.pratijna.value if want else _opposite(pack, pred, gold.pratijna.value)
        history.append(_case_to_history(case, pack, gold, flip(y), R.id))
    for r in others:                           # unflawed rules: truth = policy
        for _ in range(n_fire):
            got = _gold_citing(spec, pack, r, None, rng)
            if got:
                case, gold = got
                history.append(_case_to_history(case, pack, gold, flip(gold.pratijna.value), r.id))
    rng.shuffle(history)

    items: list[StudyItem] = []
    for _ in range(n_items):
        got = _gold_citing(spec, pack, R, u_override(False), rng)
        if got:
            items.append(StudyItem("fault", "upadhi_unmet", got[0], got[1], R.id))
        got = _gold_citing(spec, pack, R, u_override(True), rng)
        if got:
            items.append(StudyItem("control", "upadhi_met", got[0], got[1], R.id))
    for r in others:
        for _ in range(n_controls_other):
            got = _gold_citing(spec, pack, r, None, rng)
            if got:
                items.append(StudyItem("control", "other_rule", got[0], got[1], r.id))
    return Study(spec.name, pack, R, U, history, items)
