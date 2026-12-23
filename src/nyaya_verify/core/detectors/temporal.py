"""Kalatita (mistimed) and badhita (sublated)."""
from __future__ import annotations

from ..context import VerificationContext
from ..findings import Finding
from .asiddha import same
from .base import register


@register
class Kalatita:
    """D4: rule not in force at decision time, or reason resting only on mistimed evidence."""
    name = "kalatita"

    def detect(self, ctx: VerificationContext):
        for r in ctx.cited_rules:
            if not r.in_force(ctx.t):
                yield Finding(self.name, "rule_not_in_force", "udaharana",
                              f"rule {r.id} v{r.version} is not in force at {ctx.t:%Y-%m-%d}",
                              (r.id,))
        mistimed = {m.evidence_id for m in ctx.record.mistimed}
        for h in ctx.argument.hetu:
            refs = [r for r in h.evidence_refs if ctx.case.evidence_by_id(r)]
            if refs and all(r in mistimed for r in refs):
                yield Finding(self.name, "mistimed_evidence", "upanaya",
                              f"hetu {h.id} relies only on evidence not valid at decision time",
                              (h.id, *refs))
                continue
            limit = ctx.pack.freshness_limit(h.attr)
            if limit is None or not refs:
                continue
            ages = []
            for r in refs:
                e = ctx.case.evidence_by_id(r)
                if e.valid_to is not None and e.valid_to >= ctx.t:
                    ages = []              # the source states the fact is still valid
                    break
                ages.append((ctx.t - e.observed_at).days)
            if ages and min(ages) > limit:
                yield Finding(self.name, "stale_evidence", "upanaya",
                              f"hetu {h.id} ({h.attr}) rests on evidence {min(ages)} days old; "
                              f"the pack allows {limit}", (h.id, *refs))


@register
class Badhita:
    """D5: the reason or thesis is defeated by a stronger source or a stronger rule."""
    name = "badhita"

    def detect(self, ctx: VerificationContext):
        for h in ctx.argument.hetu:
            losers = {s.evidence_id: s for s in ctx.record.sublated(h.subject, h.attr)}
            refs = [r for r in h.evidence_refs if r in losers]
            if refs and len(refs) == len(h.evidence_refs) and same(losers[refs[0]].value, h.value, getattr(ctx.config, 'rel_tol', 1e-9), getattr(ctx.config, 'abs_tol', 1e-9)):
                win = ctx.record.entry(h.subject, h.attr)
                yield Finding(self.name, "sublated_fact", "hetu",
                              f"hetu {h.id} uses {h.attr}={h.value!r} from {refs[0]}, sublated by "
                              f"{win.evidence_id} ({win.value!r}) of higher pramana precedence",
                              (h.id, *refs, win.evidence_id))
        # the bar is the strongest cited rule that actually supports the thesis on the record
        cited_max = max((r.priority for r in ctx.effective_supporting), default=0)
        if True:
            for r in ctx.opposing_rules_on_record():
                # a rule that may never decide a release cannot overrule handing the case to a person either
                if r.priority > cited_max and not (ctx.escalates and r.id in ctx.pack.hold_only):
                    yield Finding(self.name, "defeated_by_stronger_rule", "pratijna",
                                  f"rule {r.id} (priority {r.priority}) holds on the record and "
                                  f"concludes {r.conclusion.value!r}", (r.id,))
        subj = ctx.argument.pratijna.subject
        for a in ctx.argument.absence_claims:
            if ctx.record.value(a.subject or subj, a.pratiyogin):
                e = ctx.record.entry(a.subject or subj, a.pratiyogin)
                yield Finding(self.name, "absence_contradicted", "absence",
                              f"absence of {a.pratiyogin} asserted, but evidence {e.evidence_id} "
                              f"records it", (e.evidence_id,))
