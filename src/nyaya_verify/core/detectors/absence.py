"""Anupalabdhi: an absence is known only through a search fit to perceive it (yogyanupalabdhi)."""
from __future__ import annotations

from datetime import timedelta

from ..context import VerificationContext
from ..findings import Finding
from .base import register


@register
class Anupalabdhi:
    """D9."""
    name = "anupalabdhi"

    def detect(self, ctx: VerificationContext):
        subj = ctx.argument.pratijna.subject
        claimed = {(a.pratiyogin, a.subject or subj) for a in ctx.argument.absence_claims}
        for h in ctx.argument.hetu:       # a negative reason is known only through a search
            if (h.attr in ctx.pack.absence_requirements and h.value is False
                    and (h.attr, h.subject) not in claimed):
                yield Finding(self.name, "negative_without_search", "absence",
                              f"hetu {h.id} states {h.attr}=False (an absence) with no absence claim "
                              f"or search behind it", (h.id,))
        for a in ctx.argument.absence_claims:
            req = ctx.pack.absence_requirements.get(a.pratiyogin)
            if req is None:
                yield Finding(self.name, "no_adequacy_standard", "absence",
                              f"no adequacy standard for absence of {a.pratiyogin}: the claim "
                              f"cannot be established", ())
                continue
            s = ctx.case.search_by_id(a.search_ref) if a.search_ref else None
            if s is None:
                yield Finding(self.name, "no_search", "absence",
                              f"absence of {a.pratiyogin} asserted with no search record", ())
                continue
            problems = []
            if s.pratiyogin != a.pratiyogin or s.subject != a.subject:
                problems.append("search is for a different target")
            missing = sorted(set(req.sources) - set(s.sources))
            if missing:
                problems.append(f"sources not searched: {missing}")
            if s.variants_checked < req.min_variants:
                problems.append(f"{s.variants_checked} name variants < {req.min_variants}")
            if req.window_days and (ctx.t - s.window_from) < timedelta(days=req.window_days):
                problems.append(f"window shorter than {req.window_days} days")
            if s.window_to < ctx.t - timedelta(days=1):
                problems.append("search ended before decision time")
            if problems:
                yield Finding(self.name, "inadequate_search", "absence",
                              f"search {s.id} cannot establish absence: " + "; ".join(problems),
                              (s.id,))
