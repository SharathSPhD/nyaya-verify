"""Tier 3, D11: the cited vyapti is conditioned by a hidden factor that fails in this case."""
from __future__ import annotations

from ..context import VerificationContext
from ..findings import Finding
from ..upadhi import find_upadhi
from .base import register


@register
class UpadhiDetector:
    """savyabhichara/upadhi_unmet. The rule's concomitance is not invariable: over the history it
    holds only where an upadhi U holds, and U is false on this case (or warning if unknown)."""
    name = "upadhi"

    def detect(self, ctx: VerificationContext):
        if not ctx.history:
            return
        cfg = ctx.config
        eps = getattr(cfg, "upadhi_eps", 0.0)
        m = getattr(cfg, "upadhi_min_counter", 2)
        cov = getattr(cfg, "upadhi_coverage", 0.8)
        for r in ctx.effective_supporting:
            if r.kind != "vyapti":
                continue
            hist = [h for h in ctx.history if h.cited == r.id] or ctx.history
            u = find_upadhi(r, hist, eps, m, cov)
            if u is None:
                continue
            c = u.condition
            val = ctx.subject_record.get(c.attr)
            if val is None:
                yield Finding(self.name, "upadhi_unknown", "udaharana",
                              f"{r.id} holds in history only when {u.text()}; not established here",
                              (r.id,), severity="warning")
            elif not c.holds(val):
                yield Finding("savyabhichara", "upadhi_unmet", "udaharana",
                              f"{r.id} holds in history only when {u.text()} "
                              f"({u.explained}/{u.failures} failures lack it); here {c.attr}={val!r}",
                              (r.id,))
