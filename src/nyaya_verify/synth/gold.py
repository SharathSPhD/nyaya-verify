"""Generic gold-argument builder (REQ-S2). Domain-agnostic: it only reads the pack's rules."""
from __future__ import annotations

from ..core.facts import resolve_record
from ..core.model import AbsenceClaim, Argument, Case, Hetu, Nigamana, Pratijna, Rebuttal, RuleRef
from ..core.pack import DomainPack


MAX_UNDECIDED = 10_000       # worlds in a row without a gold argument before a generator gives up


def require_decider(pack: DomainPack) -> None:
    """A generator that draws worlds until one has a gold argument never stops on a pack whose rules cannot decide alone."""
    if not any(r.kind == "vyapti" and r.id not in pack.hold_only for r in pack.rules):
        raise ValueError(f"pack {pack.name!r} has no rule that can decide a case (every rule is in hold_only), "
                         "so no gold argument can be built from it; use a pack with a deciding rule")


def undecided(pack: DomainPack, in_a_row: int) -> int:
    """Count one more world without a gold argument, and stop after MAX_UNDECIDED in a row."""
    if in_a_row + 1 >= MAX_UNDECIDED:
        raise ValueError(f"pack {pack.name!r}: {MAX_UNDECIDED} generated worlds in a row had no gold argument; "
                         "its rules do not fit the facts this world produces")
    return in_a_row + 1


def satisfied_vyaptis(case: Case, pack: DomainPack, subject: str, predicate: str):
    rec = resolve_record(case, pack)
    facts = rec.values_for(subject)
    rules = [r for r in pack.rule_store().in_force(case.decision_time)
             if r.kind == "vyapti" and r.conclusion.predicate == predicate and r.satisfied_by(facts)]
    return rec, rules


def build_gold(case: Case, pack: DomainPack) -> Argument | None:
    """Return the correct argument, or None if the world is undecidable or ambiguous."""
    subject, predicate = case.meta["subject"], case.meta["predicate"]
    rec, rules = satisfied_vyaptis(case, pack, subject, predicate)
    if not rules:
        return None
    top = max(r.priority for r in rules)
    tops = [r for r in rules if r.priority == top]
    if len({r.conclusion.value for r in tops}) > 1:
        return None
    deciding = [r for r in tops if r.id not in pack.hold_only]
    if not deciding:
        return None
    rule = sorted(deciding, key=lambda r: (r.id, r.version))[0]
    thesis = rule.conclusion.value
    hetu = []
    for i, c in enumerate(rule.when.all, 1):
        e = rec.entry(subject, c.attr)
        hetu.append(Hetu(id=f"h{i}", subject=subject, attr=c.attr, value=e.value,
                         evidence_refs=[e.evidence_id]))
    rebuttals = [Rebuttal(rule_id=r.id, reason=f"defeated by higher-priority {rule.id}",
                       ground="lower_priority")
                 for r in rules if r.conclusion.value != thesis]
    absence = []
    for piy in pack.absence_requirements:
        if rec.value(subject, piy) is False:
            s = next((s for s in case.searches if s.pratiyogin == piy and s.subject == subject), None)
            if s:
                absence.append(AbsenceClaim(pratiyogin=piy, subject=subject, search_ref=s.id))
    return Argument(
        case_id=case.id,
        pratijna=Pratijna(subject=subject, predicate=predicate, value=thesis),
        hetu=hetu, udaharana=[RuleRef(rule_id=rule.id, version=rule.version)],
        nigamana=Nigamana(decision=pack.decision_for(predicate, thesis)),
        rebuttals=rebuttals, absence_claims=absence,
        narrative=f"{subject}: {predicate}={thesis} because " + ", ".join(
            f"{h.attr}={h.value}" for h in hetu) + f" under {rule.id} v{rule.version}.",
    )
