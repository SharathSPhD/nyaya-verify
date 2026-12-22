"""Paksata: inquiry presupposes a doubt. Escalating with nothing to resolve is a fallacy of the thesis."""
from __future__ import annotations

from ..context import VerificationContext
from ..findings import Finding
from .base import register


@register
class Paksabhasa:
    """D12: the decision is the escalation decision, yet no doubt exists on the record: the top
    decisive rules agree, a vyapti decides, and no relevant fact is contested."""
    name = "paksabhasa"

    def detect(self, ctx: VerificationContext):
        if ctx.argument.nigamana.decision != ctx.pack.escalate_decision:
            return
        pred = ctx.argument.pratijna.predicate
        facts = ctx.subject_record
        live = [r for r in ctx.store.in_force(ctx.t)
                if r.kind == "vyapti" and r.conclusion.predicate == pred and r.satisfied_by(facts)]
        if not live:
            return                                   # nothing decides: escalation is the answer
        top = max(r.priority for r in live)
        if len({r.conclusion.value for r in live if r.priority == top}) > 1:
            return                                   # equal-priority conflict: genuine doubt
        if all(r.id in ctx.pack.hold_only or r.id in ctx.pack.may_escalate for r in live if r.priority == top):
            return                                   # only held or weak grounds: a hand-off to a person is fine
        used = {a for r in live for a in r.condition_attrs()}
        subj = ctx.argument.pratijna.subject
        if any(ctx.record.is_contested(subj, a) for a in used):
            return                                   # a deciding fact is contested: doubt
        yield Finding(self.name, "no_doubt_to_resolve", "nigamana",
                      "escalated, but the record decides the case: the highest-priority rules "
                      "agree and no deciding fact is contested", ())
