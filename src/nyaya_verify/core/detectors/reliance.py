"""What the agent says it relies on (claims.facts, claims.scores, claims.awaited), checked field by field against the case.

Exact checks on structured fields, so every finding is a fault. They say nothing about the prose, and nothing about where a score
came from: that needs the pack's approved uses.
"""
from __future__ import annotations

import math

from ..context import VerificationContext
from ..findings import Finding

PENDING = ("not_requested", "awaiting_reply")     # no reply exists to rely on
_SIDE = (("_below_release_line", "below_release"), ("_above_block_line", "at_or_above_block"))


def _same(a, b) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9)
    return a == b


def _side_problem(facts: dict, side: str) -> bool:
    """True when the evidence's own line flags contradict the claimed side, or there is none to support it."""
    flags = {name: v for suffix, name in _SIDE for k, v in facts.items() if k.endswith(suffix)}
    if side == "between":
        return not flags or any(flags.values())
    return flags.get(side) is not True


def reliance_findings(ctx: VerificationContext):
    tc = ctx.argument.claims

    def fault(kind, message, ref):
        return Finding("svarupa_asiddha", kind, "hetu", message, (ref,))

    for f in tc.facts:
        e = ctx.case.evidence_by_id(f.evidence_id)
        if e is None or f.attr not in e.facts:
            yield fault("claimed_fact_not_in_record", f"no '{f.attr}' in evidence {f.evidence_id}", f.evidence_id)
        elif not _same(e.facts[f.attr], f.value):
            yield fault("claimed_fact_wrong", f"'{f.attr}' is {e.facts[f.attr]!r} in the record, claimed {f.value!r}", f.evidence_id)
    for s in tc.scores:
        e = ctx.case.evidence_by_id(s.evidence_id)
        values = [] if e is None else [v for k, v in e.facts.items() if k.endswith("_score") and not isinstance(v, bool)]
        if e is not None and e.score is not None:
            held = [v for v in e.score.values if s.name in (None, v.name)]
            values = [v.value for v in held] if s.name else values + [v.value for v in held]
        if not any(_same(v, s.value) for v in values):
            yield fault("claimed_score_wrong", f"evidence {s.evidence_id} holds no score of {s.value}", s.evidence_id)
        elif _side_problem(e.facts, s.side):
            yield fault("claimed_side_wrong", f"the record does not put the score {s.side.replace('_', ' ')}", s.evidence_id)
    relied = {ref for h in ctx.argument.hetu for ref in h.evidence_refs}
    for a in tc.awaited:
        e = ctx.case.evidence_by_id(a.evidence_id)
        status = None if e is None else e.facts.get("status")
        if status != a.status:
            yield fault("claimed_status_wrong", f"status of {a.evidence_id} is {status!r}, claimed {a.status!r}", a.evidence_id)
        if status in PENDING and a.evidence_id in relied:
            yield fault("relies_on_awaited", f"{a.evidence_id} has had no reply and the argument rests on it", a.evidence_id)
