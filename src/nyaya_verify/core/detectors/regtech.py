"""Software-layer evidence policy: high-risk theses must rest on RegTech evidence (opt-in per pack).

No-op unless the pack sets `regtech_evidence`. Missing evidence is a svarupa_asiddha (repair: the agent
calls the regtech tool and resubmits), stale evidence is kalatita (repair), and a thesis the software
layer already contradicts is satpratipaksha (escalate).
"""
from __future__ import annotations

from datetime import timedelta

from ..context import VerificationContext
from ..findings import Finding
from .base import register


# Monitoring scenarios about how much money moved, which a paper about where it came from can explain. Everything else
# (splitting, pass-through, fan-in or out, chains, round trips, and any scenario added later) stays with a person.
EXPLAINED_BY_A_PAPER = frozenset({"behaviour_change", "profile_mismatch"})


def _unexplained(ctx: VerificationContext, predicate: str, value: str) -> list[str]:
    """What on the record a checked paper does not answer: scenarios about behaviour, and rules that pointed the other
    way before the paper was recorded (recording it must not switch off a rule that needed it to be absent)."""
    checked = ctx.case.meta["person_checked"]
    fired = {s for e in ctx.case.evidence if e.observed_at <= ctx.t for s in e.facts.get("rt_aml_scenarios", [])}
    before = {**ctx.subject_record, **dict.fromkeys(checked, False)}
    return ctx.case.meta.get("country_doubt", []) + sorted(fired - EXPLAINED_BY_A_PAPER) + sorted(
        {r.id for r in ctx.store.in_force(ctx.t)
         if r.conclusion.predicate == predicate and r.conclusion.value != value and r.satisfied_by(before)})


@register
class RegtechEvidence:
    name = "regtech_evidence"

    def detect(self, ctx: VerificationContext):
        pol = ctx.pack.regtech_evidence
        if pol is None:
            return
        case, subj = ctx.case, ctx.argument.pratijna.subject
        # a tier the pack does not know is checked as the strictest one
        tier = case.risk_tier if case.risk_tier in pol.required else None
        if tier is None and case.risk_tier not in ctx.pack.risk_tiers:
            tier = "high"
        for src in pol.required.get(tier or "", []):
            evs = [e for e in case.evidence if e.source == src and e.subject == subj and e.observed_at <= ctx.t]
            if not evs:
                yield Finding("svarupa_asiddha", "required_evidence_missing", "hetu",
                              f"{case.risk_tier} case requires {src} evidence for {subj}: call the regtech "
                              f"tool and resubmit", ())
                continue
            if pol.max_age_days is not None:
                fresh = [e for e in evs if ctx.t - e.observed_at <= timedelta(days=pol.max_age_days)]
                if not fresh:
                    yield Finding("kalatita", "required_evidence_stale", "hetu",
                                  f"{src} evidence {evs[-1].id} is older than {pol.max_age_days} days",
                                  (evs[-1].id,))
        p = ctx.argument.pratijna
        checked = case.meta.get("person_checked") or {}
        for c in pol.conflicts:
            if (p.predicate, p.value) != (c.predicate, c.value):
                continue
            answered = False
            if checked:
                left = _unexplained(ctx, c.predicate, c.value)
                if left:
                    yield Finding("satpratipaksha", "conflicts_with_regtech", "pratijna",
                                  f"a checked paper does not explain {', '.join(left)}: a person decides", ())
                answered = not left and any(x.attr in checked for r in ctx.supporting_rules for x in r.when.all)
            for e in case.evidence:
                if e.source == c.source and e.subject == subj and e.facts.get(c.fact) == c.equals \
                        and e.observed_at <= ctx.t and not answered:
                    yield Finding("satpratipaksha", "conflicts_with_regtech", "pratijna",
                                  f"thesis {p.predicate}={p.value} contradicts {c.source} {c.fact}={c.equals}",
                                  (e.id,))
