"""Boundary faults: values a hair on the wrong side of a threshold (kept out of the frozen registry).

The hetu states the true (record) value, so provenance is clean, but the cited rule's numeric
condition fails by a small margin. By world semantics the argument is unlicensed.
"""
from __future__ import annotations

import random

from ..core.facts import resolve_record
from ..core.model import Argument, Case
from ..core.pack import DomainPack
from .faults import FaultLabel, _cited, _copy


def boundary_threshold(case: Case, arg: Argument, pack: DomainPack, rng: random.Random, rel: float = 0.01):
    rule = _cited(arg, pack)
    conds = {c.attr: c for c in rule.when.all if c.op in ("ge", "gt", "le", "lt")
             and isinstance(c.value, (int, float)) and not isinstance(c.value, bool)}
    cands = [h for h in arg.hetu if h.attr in conds]
    if not cands:
        return None
    h0 = rng.choice(cands)
    c = conds[h0.attr]
    isint = isinstance(c.value, int)
    delta = max(1, round(abs(c.value) * rel)) if isint else abs(c.value) * rel or 0.01
    new = c.value - delta if c.op in ("ge", "gt") else c.value + delta
    if c.op == "gt":
        new = c.value
    if c.op == "lt":
        new = c.value
    new = int(new) if isint else round(new, 4)
    case2, arg2 = _copy(case, arg)
    h = next(x for x in arg2.hetu if x.id == h0.id)
    for e in case2.evidence:
        if e.id in h.evidence_refs:
            e.facts[h.attr] = new
    h.value = new
    if c.holds(new):
        return None
    rec = resolve_record(case2, pack)
    if rec.value(h.subject, h.attr) != new:
        return None
    return case2, arg2, FaultLabel("savyabhichara", "boundary_threshold", "subtle")
