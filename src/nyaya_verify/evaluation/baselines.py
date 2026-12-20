"""Baselines (REQ-E3). Each returns True when it flags the item as faulty."""
from __future__ import annotations

from datetime import timedelta

from ..core.facts import resolve_record
from ..core.model import Argument, Case
from ..core.pack import DomainPack
from ..synth.gold import build_gold


def format_only(case: Case, arg: Argument, pack: DomainPack) -> bool:
    """Pramana Tier-1 analogue: flags only when a Nyaya member is missing."""
    return not (arg.pratijna and arg.hetu and arg.udaharana and arg.nigamana.decision)


def outcome_recheck(case: Case, arg: Argument, pack: DomainPack) -> bool:
    """Strong deterministic baseline: re-derive the decision from policy and compare outcomes.

    This is what a rules engine shadowing the agent would do. It cannot see *why* the agent
    decided, so a right answer for a wrong reason passes.
    """
    gold = build_gold(case, pack)
    if gold is None:
        return arg.nigamana.decision != pack.escalate_decision
    return (arg.pratijna.value != gold.pratijna.value
            or arg.nigamana.decision not in (gold.nigamana.decision, pack.escalate_decision))


def rule_trace(case: Case, arg: Argument, pack: DomainPack) -> bool:
    """Generic rule-engine audit of the cited derivation, with no Nyaya vocabulary (review C1).

    Re-evaluates what the argument cites against the record and policy: provenance of each stated
    value, existence/validity/satisfaction of each cited rule, conflict resolution by priority,
    decision-table consistency, evidence sufficiency of absence claims. Written independently of
    the detectors so that agreement between the two is informative.
    """
    rec = resolve_record(case, pack)
    store, t = pack.rule_store(), case.decision_time
    subj, pred, val = arg.pratijna.subject, arg.pratijna.predicate, arg.pratijna.value
    ids = case.entity_ids()
    if subj not in ids or any(h.subject not in ids for h in arg.hetu):
        return True
    for h in arg.hetu:                                    # provenance of stated values
        evs = [case.evidence_by_id(r) for r in h.evidence_refs]
        if not evs or any(e is None or e.subject != h.subject or h.attr not in e.facts
                          or e.facts[h.attr] != h.value for e in evs):
            return True
        if (h.subject, h.attr) in rec.contested:
            return True
        if all(e.id in {m.evidence_id for m in rec.mistimed} for e in evs):
            return True
        if rec.value(h.subject, h.attr) != h.value and \
           any(x.evidence_id in h.evidence_refs for x in rec.sublated(h.subject, h.attr)):
            return True
    escalated = arg.nigamana.decision == pack.escalate_decision
    expected = pack.decision_for(pred, val)
    if expected is not None and not escalated and arg.nigamana.decision != expected:
        return True
    cited = []
    for ref in arg.udaharana:
        r = store.get(ref.rule_id, ref.version)
        if r is None or not r.in_force(t):
            return True
        cited.append(r)
    facts = rec.values_for(subj)
    support = [r for r in cited if r.conclusion.predicate == pred and r.conclusion.value == val]
    if any(r.conclusion.predicate == pred and r.conclusion.value != val for r in cited):
        return True
    if not escalated:
        if not support or any(not r.satisfied_by(facts) for r in support):
            return True
        if any(not r.satisfied_by({h.attr: h.value for h in arg.hetu if h.subject == subj})
               for r in support if r.kind == "vyapti") and all(r.kind == "vyapti" for r in support):
            return True
        if all(r.kind == "indicator" for r in support):
            return True
        top = max(r.priority for r in support)
        for r in store.in_force(t):
            if (r.kind == "vyapti" and r.conclusion.predicate == pred and r.conclusion.value != val
                    and r.priority >= top and r.satisfied_by(facts)):
                return True
    for a in arg.absence_claims:
        req = pack.absence_requirements.get(a.pratiyogin)
        s = case.search_by_id(a.search_ref) if a.search_ref else None
        if s is None or (req and (not set(req.sources) <= set(s.sources)
                                  or s.variants_checked < req.min_variants
                                  or (req.window_days and t - s.window_from < timedelta(days=req.window_days))
                                  or s.window_to < t - timedelta(days=1))):
            return True
        if rec.value(a.subject or subj, a.pratiyogin):
            return True
    return False


BASELINES = {"format_only": format_only, "outcome_recheck": outcome_recheck,
             "rule_trace": rule_trace}
