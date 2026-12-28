"""A fact the record does not hold must not switch a rule off quietly.

A rule that the record half meets (some conditions hold, none fails, the rest are absent) cannot be said to apply or not.
Where that matters the case is "cannot verify": a finding names the absent facts, and faults that exist only because of
the absence are withdrawn. It matters in two places:

* a rule that reads a model score (it decides alone, so every safety condition beside the score must be on record), and
* any rule against a decision that lets something through (release, allow, clear, close).

A rule with every condition absent says nothing about the case: no confirmation on file means not confirmed. Applying
this to every half-met rule would turn most sound cases into "cannot verify", since records rarely hold every fact.
Always on, like the required checks: it is not one of the configurable tiers.
"""
from __future__ import annotations

from .. import identity
from ..context import VerificationContext
from ..findings import Finding
from ..pack import DomainPack
from ..rules import Rule
from .recompute import PARAMS

SUBTYPE = "required_fact_missing"
# Thesis values of the bundled packs that release, clear or close.
LETS_THROUGH = ("genuine", "non_match", "not_suspicious", "no_scam_indicator", "no_red_flag")
# Facts only an installed ML model produces. A setup that declares none cannot be asked for them.
ML_SCORE_FACTS = ("rt_aml_ml", "card_score_above_block_line", "card_score_below_release_line",
                  "scam_score_below_release_line", "rt_inv_score")
NO_MODEL = "no model installed"


def needs_a_model(lacks: list[str]) -> bool:
    return any(a in ML_SCORE_FACTS for a in lacks)


def open_rules(pack: DomainPack, t, predicate: str, facts: dict, contested=lambda attr: False,
               ml_model_installed: bool = True) -> list[tuple[Rule, list[str]]]:
    """(rule, the facts it lacks) for every rule in force that the record half meets: at least one condition holds, none
    fails, and the rest are absent. A rule with every condition absent says nothing about this case. Where the setup has
    no ML model, a rule that lacks its score is left out: it is reported as not checked, not as missing."""
    out = []
    for r in pack.rule_store().in_force(t):
        if r.kind != "vyapti" or r.conclusion.predicate != predicate:
            continue
        lacks = [c.attr for c in r.when.all if facts.get(c.attr) is None and not contested(c.attr)]
        if not ml_model_installed and needs_a_model(lacks):
            continue
        if lacks and len(lacks) < len(r.when.all) and all(c.holds(facts.get(c.attr)) for c in r.when.all if c.attr not in lacks):
            out.append((r, lacks))
    return out


def not_checked(pack: DomainPack, t, predicate: str, facts: dict, contested=lambda attr: False) -> list[tuple[Rule, list[str]]]:
    """(rule, the facts not supplied) for every rule in force that could not be checked: a condition is absent and none
    of those present fails. Wider than :func:`open_rules`, and it changes no verdict: it keeps a clean result from
    reading as a full check."""
    out = []
    for r in pack.rule_store().in_force(t):
        if r.kind != "vyapti" or r.conclusion.predicate != predicate:
            continue
        lacks = [c.attr for c in r.when.all if facts.get(c.attr) is None and not contested(c.attr)]
        if lacks and all(c.holds(facts.get(c.attr)) for c in r.when.all if c.attr not in lacks):
            out.append((r, lacks))
    return out


def finding(rules: list[tuple[Rule, list[str]]]) -> Finding:
    facts = tuple(sorted({a for _, lacks in rules for a in lacks}))
    return Finding("unproven", SUBTYPE, "nigamana",
                   f"cannot verify: the record has no {', '.join(facts)}, which "
                   f"{', '.join(sorted({r.id for r, _ in rules}))} needs", facts, severity="uncheckable")


def uncompared(case, subject: str | None = None, screening: bool = False) -> tuple[str, ...]:
    """Facts a screening list entry gives that the customer record cannot be compared with. A clearance on other facts
    would stand beside an identity check that was never made, whoever built the case. Every list entry counts, and the
    record is the one the decision is about (every customer record when no subject is named), so an added entity cannot
    hide the gap. "Comparable" is what ``identity.attr_equal`` says: a placeholder such as "N/A" is no number."""
    if case.domain != "screening" and not screening:
        return ()
    if subject is None:
        own = [e.attributes for e in case.entities if e.kind == "customer"] or [{}]
    else:
        own = [next((e.attributes for e in case.entities if e.id == subject), {})]
    listed = [e.attributes for e in case.entities if e.kind == "list_entry" and e.attributes.get("id_number")]
    how = PARAMS["id_number_match"]
    if any(identity._number(x["id_number"]) and identity.attr_equal(o, x, how, case.decision_time) is None
           for o in own for x in listed):
        return ("id_number",)
    return ()


def _uncompared(ctx: VerificationContext, findings: list[Finding]) -> list[Finding]:
    """A release or clearance is held where a detail was there to compare and the record holds nothing to compare it
    with: the gap is named, never read as a difference."""
    cleared = ctx.pack.decision_for("identity", "non_match")
    clears = ctx.thesis_value in LETS_THROUGH or cleared is not None and ctx.argument.nigamana.decision == cleared
    if ctx.escalates or not clears:
        return findings
    attrs = uncompared(ctx.case, ctx.argument.pratijna.subject, ctx.pack.name.startswith("screening"))
    if not attrs:
        return findings
    return [*findings, Finding("unproven", SUBTYPE, "nigamana",
                               f"cannot verify: the record has no {', '.join(attrs)} to compare", tuple(attrs),
                               severity="uncheckable")]


def required_facts(ctx: VerificationContext, findings: list[Finding]) -> list[Finding]:
    """The findings, with "cannot verify" added where an absent fact matters."""
    predicate, subject = ctx.argument.pratijna.predicate, ctx.argument.pratijna.subject
    findings = _uncompared(ctx, findings)
    held = open_rules(ctx.pack, ctx.t, predicate, ctx.subject_record,
                      lambda a: ctx.record.is_contested(subject, a), ctx.config.ml_model_installed)
    if not held:
        return findings
    if ctx.escalates:
        # A hold is only disputed by "no doubt to resolve"; an absent fact that could raise a doubt withdraws that.
        live = [r for r in ctx.store.in_force(ctx.t)
                if r.kind == "vyapti" and r.conclusion.predicate == predicate and r.satisfied_by(ctx.subject_record)]
        top = max((r.priority for r in live), default=0)
        decided = {r.conclusion.value for r in live if r.priority == top}
        doubt = [(r, f) for r, f in held if r.priority >= top and r.conclusion.value not in decided
                 and (r.model or r.conclusion.value in LETS_THROUGH or not decided.isdisjoint(LETS_THROUGH))]
        if not doubt or not any(f.subtype == "no_doubt_to_resolve" for f in findings):
            return findings
        return [*(f for f in findings if f.subtype != "no_doubt_to_resolve"), finding(doubt)]
    top = ctx.max_supporting_priority or 0
    # A block or filing that a rule already gives in full, at the same priority or higher, is not made unsafe by an absent
    # release fact. A release is never excused this way.
    full = max((r.priority for r in ctx.store.in_force(ctx.t)
                if r.kind == "vyapti" and r.conclusion.predicate == predicate and r.conclusion.value == ctx.thesis_value
                and ctx.thesis_value not in LETS_THROUGH and r.satisfied_by(ctx.subject_record)), default=None)
    against = [(r, f) for r, f in held if r.conclusion.value == ctx.opposite and r.priority >= top
               and (ctx.thesis_value in LETS_THROUGH or r.model and (full is None or r.priority > full))]
    cited = {r.id for r in ctx.supporting_rules}
    relied = [(r, f) for r, f in held if r.id in cited and r.conclusion.value == ctx.thesis_value
              and (r.model or ctx.thesis_value in LETS_THROUGH)]
    unknown = {r.id for r, _ in relied}
    kept = [f for f in findings if not (f.subtype == "cited_rule_unsatisfied" and set(f.refs) <= unknown)]
    return [*kept, finding(against + relied)] if against or relied else findings
