"""Asiddha (unestablished reason): ashraya, svarupa, vyapyatva."""
from __future__ import annotations

import math
import re

from ..context import VerificationContext
from ..findings import Finding
from .base import register


def same(a, b, rel_tol: float = 1e-9, abs_tol: float = 1e-9) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b or a == b and type(a) is type(b)
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return math.isclose(a, b, rel_tol=rel_tol, abs_tol=abs_tol)
    return a == b


@register
class AshrayaAsiddha:
    """D1: the subject of the thesis or of a reason does not exist in the case."""
    name = "ashraya_asiddha"

    def detect(self, ctx: VerificationContext):
        ids = ctx.case.entity_ids()
        p = ctx.argument.pratijna
        if p.subject not in ids:
            yield Finding(self.name, "unknown_thesis_subject", "pratijna",
                          f"thesis subject {p.subject!r} is not an entity of case {ctx.case.id}",
                          (p.subject,))
        for h in ctx.argument.hetu:
            if h.subject not in ids:
                yield Finding(self.name, "unknown_hetu_subject", "hetu",
                              f"hetu {h.id} is about unknown subject {h.subject!r}", (h.id,))


def _scope_gap(ctx, attr, ev):
    """Avacchedaka: evidence that states a limiter must state the one the attribute requires.
    An unstated limiter is unknown, not a mismatch."""
    req = ctx.pack.attr_scopes.get(attr)
    if not req or all(k not in ev.scope or ev.scope[k] == v for k, v in req.items()):
        return None
    return req


@register
class SvarupaAsiddha:
    """D2: the stated reason is not present in the cited record (fabricated or unbound)."""
    name = "svarupa_asiddha"

    def detect(self, ctx: VerificationContext):
        for pat in ctx.pack.certainty_markers:   # wording check: a blunt lexicon, off unless the pack sets it
            m = re.search(pat, ctx.argument.narrative, re.IGNORECASE)
            if m:
                yield Finding(self.name, "unwarranted_certainty", "nigamana",
                              f"narrative asserts certainty the evidence cannot support: {m.group(0)!r}", ())
                break
        ids = ctx.case.entity_ids()
        rt, at = getattr(ctx.config, "rel_tol", 1e-9), getattr(ctx.config, "abs_tol", 1e-9)
        for h in ctx.argument.hetu:
            if h.subject not in ids:
                continue  # ashraya covers it
            if ctx.record.is_contested(h.subject, h.attr):
                c = ctx.record.contested[(h.subject, h.attr)]
                yield Finding(self.name, "tied_evidence", "upanaya",
                              f"hetu {h.id} relies on {h.attr}, which equally strong evidence "
                              f"{[e.evidence_id for e in c]} reports with conflicting values; "
                              f"the fact is not established", (h.id, *[e.evidence_id for e in c]))
            if not h.evidence_refs:
                yield Finding(self.name, "unbound_hetu", "upanaya",
                              f"hetu {h.id} ({h.attr}) cites no evidence", (h.id,))
                continue
            for ref in h.evidence_refs:
                ev = ctx.case.evidence_by_id(ref)
                if ev is None:
                    yield Finding(self.name, "foreign_evidence", "upanaya",
                                  f"hetu {h.id} cites evidence {ref} not in the case", (h.id, ref))
                elif ev.subject != h.subject or h.attr not in ev.facts:
                    yield Finding(self.name, "not_in_evidence", "upanaya",
                                  f"evidence {ref} says nothing about {h.subject}.{h.attr}",
                                  (h.id, ref))
                elif _scope_gap(ctx, h.attr, ev):
                    yield Finding(self.name, "scope_mismatch", "upanaya",
                                  f"hetu {h.id} uses {h.attr} from {ref}, whose scope "
                                  f"{ev.scope or '{}'} differs from the {_scope_gap(ctx, h.attr, ev)} "
                                  f"the rule requires", (h.id, ref))
                elif not same(ev.facts[h.attr], h.value, rt, ctx.pack.attr_tolerances.get(h.attr, at)):
                    typed = (" (send it with its JSON type, not as text)"
                             if isinstance(h.value, str) and not isinstance(ev.facts[h.attr], str) else "")
                    yield Finding(self.name, "fabricated_value", "upanaya",
                                  f"hetu {h.id} states {h.attr}={h.value!r} but evidence {ref} "
                                  f"records {ev.facts[h.attr]!r}{typed}", (h.id, ref))
        yield from self.rebuttal_findings(ctx, self.name)


    @staticmethod
    def rebuttal_findings(ctx: VerificationContext, name: str):
        top = ctx.max_supporting_priority
        for rb in ctx.argument.rebuttals:
            if not rb.ground:
                if getattr(ctx.config, "rebuttal_requires_ground", False):
                    yield Finding(name, "untyped_rebuttal", "rebuttal",
                                  f"rebuttal of {rb.rule_id} gives free text only; no checkable ground",
                                  (rb.rule_id,))
                continue
            versions = [r for r in ctx.pack.rules if r.id == rb.rule_id]
            live = [r for r in versions if r.in_force(ctx.t)]
            rival = max(live, key=lambda r: r.version) if live else None
            if rb.ground == "not_in_force":
                ok = rival is None and bool(versions)
            elif rival is None:
                ok = False
            elif rb.ground == "conditions_unmet":
                ok = not rival.satisfied_by(ctx.subject_record)
            elif rb.ground == "lower_priority":
                ok = top is not None and rival.priority < top
            else:
                ok = False
            if not ok:
                known = ("" if rb.ground in ("lower_priority", "conditions_unmet", "not_in_force")
                         else " (a ground is one of lower_priority, conditions_unmet, not_in_force)")
                yield Finding(name, "rebuttal_ground_false", "rebuttal",
                              f"rebuttal of {rb.rule_id} claims {rb.ground!r}, which the record and "
                              f"policy do not support{known}", (rb.rule_id,))


@register
class VyapyatvaAsiddha:
    """D3: the cited universal rule is not in the policy store."""
    name = "vyapyatva_asiddha"

    def detect(self, ctx: VerificationContext):
        for ref in ctx.argument.udaharana:
            if ctx.store.get(ref.rule_id, ref.version) is None:
                yield Finding(self.name, "unknown_rule", "udaharana",
                              f"rule {ref.rule_id} v{ref.version} is not in the vyapti store",
                              (ref.rule_id,))
