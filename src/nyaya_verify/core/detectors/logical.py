"""Viruddha, savyabhichara, satpratipaksha: the logical relation between reason and thesis."""
from __future__ import annotations

from ..context import VerificationContext
from ..findings import Finding
from .base import register


@register
class Viruddha:
    """D6: a cited rule proves the opposite, or the decision contradicts the thesis."""
    name = "viruddha"

    def detect(self, ctx: VerificationContext):
        opp = ctx.opposite
        for r in ctx.cited_rules:
            if r.conclusion.predicate == ctx.argument.pratijna.predicate and r.conclusion.value == opp:
                yield Finding(self.name, "rule_proves_opposite", "udaharana",
                              f"cited rule {r.id} concludes {opp!r}, the opposite of the thesis",
                              (r.id,))
        p, n = ctx.argument.pratijna, ctx.argument.nigamana
        expected = ctx.pack.decision_for(p.predicate, p.value)
        if expected is not None and n.decision not in (expected, ctx.pack.escalate_decision):
            yield Finding(self.name, "decision_contradicts_thesis", "nigamana",
                          f"thesis {p.predicate}={p.value} requires decision {expected!r}, "
                          f"argument decides {n.decision!r}", ())


@register
class Savyabhichara:
    """D7: the reason does not invariably carry the thesis (too broad, or merely an indicator)."""
    name = "savyabhichara"

    def detect(self, ctx: VerificationContext):
        sup = ctx.supporting_rules
        if not sup:
            # a thesis with no cited rule concluding it is unlicensed, whatever else is cited;
            # escalating is always safe, so it needs no licence
            if not ctx.escalates:
                yield Finding(self.name, "no_supporting_rule", "udaharana",
                              "no cited rule concludes the thesis", ())
            return
        vyaptis = [r for r in sup if r.kind == "vyapti" and r.id not in ctx.pack.hold_only]
        if not vyaptis and any(r.kind == "vyapti" for r in sup):
            if not ctx.escalates:
                yield Finding(self.name, "hold_only", "udaharana",
                              "thesis rests only on rules that hold a case for a person and never decide it: "
                              + ", ".join(r.id for r in sup), tuple(r.id for r in sup))
            return
        if not vyaptis:
            yield Finding(self.name, "indicator_only", "udaharana",
                          "thesis rests only on indicator rules, which are not invariable: "
                          + ", ".join(r.id for r in sup), tuple(r.id for r in sup))
            return
        if not any(r.satisfied_by(ctx.stated_facts) for r in vyaptis):
            stated = set(ctx.stated_facts)
            missing = sorted({a for r in vyaptis for a in r.condition_attrs()} - stated)
            if any(not r.condition_attrs() <= stated for r in vyaptis) and missing:
                yield Finding(self.name, "incomplete_hetu", "hetu",
                              f"reason omits conditions of the cited vyapti: {missing}",
                              tuple(missing))
            else:
                yield Finding(self.name, "hetu_fails_condition", "hetu",
                              "stated reasons do not satisfy the cited vyapti's conditions",
                              tuple(r.id for r in vyaptis))
        # review A2: every cited vyapti that supports the thesis must hold on the record
        eff = {(r.id, r.version) for r in ctx.effective_supporting}
        bad = [r for r in vyaptis if (r.id, r.version) not in eff and r.in_force(ctx.t)]
        if bad:
            yield Finding(self.name, "cited_rule_unsatisfied", "udaharana",
                          "cited vyapti does not hold on the record: "
                          + ", ".join(f"{r.id} v{r.version}" for r in bad),
                          tuple(r.id for r in bad))


@register
class Satpratipaksha:
    """D8: an equally strong counter-reason holds on the record and is not rebutted."""
    name = "satpratipaksha"

    def detect(self, ctx: VerificationContext):
        top = ctx.max_supporting_priority
        if top is None or ctx.escalates:
            return          # unlicensed thesis is savyabhichara; escalation resolves a tie
        for r in ctx.opposing_rules_on_record():
            if r.kind == "vyapti" and r.priority == top and not ctx.rebutted(r.id):
                yield Finding(self.name, "unrebutted_counter_reason", "hetu",
                              f"rule {r.id} (priority {r.priority}) holds on the record, "
                              f"concludes {r.conclusion.value!r}, and is not rebutted", (r.id,))
