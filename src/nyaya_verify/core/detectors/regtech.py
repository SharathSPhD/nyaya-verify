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
        for c in pol.conflicts:
            if (p.predicate, p.value) != (c.predicate, c.value):
                continue
            for e in case.evidence:
                if e.source == c.source and e.subject == subj and e.facts.get(c.fact) == c.equals \
                        and e.observed_at <= ctx.t:
                    yield Finding("satpratipaksha", "conflicts_with_regtech", "pratijna",
                                  f"thesis {p.predicate}={p.value} contradicts {c.source} {c.fact}={c.equals}",
                                  (e.id,))
