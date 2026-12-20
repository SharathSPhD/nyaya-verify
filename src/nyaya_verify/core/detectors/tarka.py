"""Tarka (tier 2): counterfactual load test of each reason. Warnings only."""
from __future__ import annotations

from ..context import VerificationContext
from ..findings import Finding
from .base import register


@register
class Tarka:
    """D10: if a reason can be removed and the cited vyapti still holds, it was not load-bearing."""
    name = "tarka"

    def detect(self, ctx: VerificationContext):
        vyaptis = [r for r in ctx.supporting_rules if r.kind == "vyapti"]
        if not vyaptis:
            return
        needed = {a for r in ctx.cited_rules for a in r.condition_attrs()}
        for h in ctx.argument.hetu:
            if h.attr in needed:
                continue
            without = {k: v for k, v in ctx.stated_facts.items() if k != h.attr}
            if any(r.satisfied_by(without) for r in vyaptis):
                yield Finding(self.name, "non_load_bearing_reason", "hetu",
                              f"removing hetu {h.id} ({h.attr}) leaves the conclusion intact",
                              (h.id,), severity="warning")
