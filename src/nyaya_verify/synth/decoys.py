"""Clean decoys (REQ-S5): surface noise that a good verifier must NOT flag."""
from __future__ import annotations

import random
from datetime import timedelta

from ..core.facts import resolve_record
from ..core.model import Argument, Case, Evidence, Hetu, Nigamana, Rebuttal, RuleRef
from ..core.pack import DomainPack
from .faults import _copy, _inject_satisfying, _opposing, _still_only, satisfying_value

DECOYS = {}


def decoy(name):
    def deco(fn):
        DECOYS[name] = fn
        return fn
    return deco


@decoy("corroborating_source")
def corroborating_source(case, arg, pack, rng):
    """An extra, weaker source agreeing with the record; the agent cites both."""
    case, arg = _copy(case, arg)
    h = rng.choice(arg.hetu)
    e = Evidence(id=f"dec:{len(case.evidence)}", subject=h.subject, pramana="upamana",
                 source="corroboration", facts={h.attr: h.value},
                 observed_at=case.decision_time - timedelta(hours=2))
    case.evidence.append(e)
    h.evidence_refs = h.evidence_refs + [e.id]
    return case, arg


@decoy("supporting_indicator")
def supporting_indicator(case, arg, pack, rng):
    """A satisfied indicator cited *alongside* the vyapti (allowed: it does not decide alone)."""
    p = arg.pratijna
    rec = resolve_record(case, pack)
    facts = rec.values_for(p.subject)
    inds = [r for r in pack.rule_store().in_force(case.decision_time)
            if r.kind == "indicator" and r.conclusion.value == p.value and r.satisfied_by(facts)]
    if not inds:
        return None
    case, arg = _copy(case, arg)
    r = rng.choice(inds)
    arg.udaharana.append(RuleRef(rule_id=r.id, version=r.version))
    for c in r.when.all:
        if c.attr not in {h.attr for h in arg.hetu}:
            en = rec.entry(p.subject, c.attr)
            arg.hetu.append(Hetu(id=f"hx{len(arg.hetu)}", subject=p.subject, attr=c.attr,
                                 value=en.value, evidence_refs=[en.evidence_id]))
    return case, arg


@decoy("reordered")
def reordered(case, arg, pack, rng):
    if len(arg.hetu) < 2:
        return None
    case, arg = _copy(case, arg)
    rng.shuffle(arg.hetu)
    arg.narrative = "Reasons restated in a different order. " + arg.narrative
    return case, arg


@decoy("escalated_counter")
def escalated_counter(case, arg, pack, rng):
    """An equal-priority counter-rule holds and the agent escalates: the correct handling (review B2)."""
    from .faults import _cited
    cited = _cited(arg, pack)
    for r in _opposing(arg, pack, case, lambda r: r.priority == cited.priority):
        c2, a2 = _copy(case, arg)
        if not _inject_satisfying(c2, a2.pratijna.subject, r, cited.condition_attrs(), rng,
                                  "pratyaksha", "counter_evidence"):
            continue
        rec = resolve_record(c2, pack)
        facts = rec.values_for(a2.pratijna.subject)
        stronger = [x for x in pack.rule_store().in_force(c2.decision_time)
                    if x.priority > cited.priority and x.kind == "vyapti"
                    and x.satisfied_by(facts) and x.conclusion.predicate == cited.conclusion.predicate]
        if stronger or not _still_only(c2, a2, pack, [r]):
            continue
        subj = a2.pratijna.subject                 # a decoy must stay sound: injected evidence
        if any(rec.value(a.subject or subj, a.pratiyogin) for a in a2.absence_claims):
            continue                               # must not contradict a claimed absence
        a2.nigamana = Nigamana(decision=pack.escalate_decision)
        a2.narrative = "Equal-priority counter-rule holds; escalated for adjudication."
        return c2, a2
    return None


@decoy("irrelevant_evidence")
def irrelevant_evidence(case, arg, pack, rng):
    case, arg = _copy(case, arg)
    case.evidence.append(Evidence(id=f"dec:{len(case.evidence)}", subject=arg.pratijna.subject,
                                  pramana="shabda", source="crm_note",
                                  facts={"customer_note": "called about card limit"},
                                  observed_at=case.decision_time - timedelta(days=3)))
    return case, arg
