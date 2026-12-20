"""Fault oracle for case-record experiments (SPEC §4 and §5 read literally, not the detector code).

It answers "does this argument really commit class X on this case?" from world semantics alone.
It deliberately does not import `core.facts`, `core.rules` or `core.detectors`: record resolution
(REQ-F1..F3), rule satisfaction and search adequacy are re-implemented here from the spec text, and
`tests/test_oracle_independence.py` checks it against the verifier's own resolution on many worlds.
"""
from __future__ import annotations

from datetime import timedelta
from typing import Any

_CMP = {"eq": lambda a, b: a == b, "ne": lambda a, b: a != b, "gt": lambda a, b: a > b,
        "ge": lambda a, b: a >= b, "lt": lambda a, b: a < b, "le": lambda a, b: a <= b,
        "in": lambda a, b: a in b}


def _valid(ev, t) -> bool:
    if ev.observed_at > t:
        return False
    lo, hi = ev.valid_from, ev.valid_to
    return not ((lo is not None and t < lo) or (hi is not None and t > hi))


def resolve(case, pack) -> tuple[dict, dict]:
    """(record, sublated): record[(subject, attr)] = (value, evidence_id); sublated[...] = [values]."""
    order = {p: i for i, p in enumerate(pack.pramana_precedence)}
    worst = len(order)
    record, sublated = {}, {}
    claims: dict[tuple, list[tuple]] = {}
    for ev in case.evidence:
        if not _valid(ev, case.decision_time):
            continue                                            # REQ-F3
        rank = order.get(ev.pramana, worst)                     # lower index = stronger
        for attr, val in ev.facts.items():
            claims.setdefault((ev.subject, attr), []).append((rank, -ev.observed_at.timestamp(), ev.id, val))
    for key, cs in claims.items():
        cs.sort(key=lambda c: (c[0], c[1]))                     # REQ-F1: pramana, then latest
        win = cs[0]
        record[key] = (win[3], win[2])
        lost = [c[3] for c in cs[1:] if c[3] != win[3]]
        if lost:
            sublated[key] = lost                                # REQ-F2
    return record, sublated


def _satisfied(rule, facts: dict[str, Any]) -> bool:
    for c in rule.when.all:
        v = facts.get(c.attr)
        if v is None:
            return False
        try:
            if not _CMP[c.op](v, c.value):
                return False
        except TypeError:
            return False
    return True


def _search_weak(s, req, t) -> bool:
    if s.window_to < t - timedelta(days=1):
        return True
    if req.window_days and s.window_from > t - timedelta(days=req.window_days):
        return True
    return s.variants_checked < req.min_variants or any(src not in s.sources for src in req.sources)


def oracle(case, arg, pack) -> set[str]:
    """Classes this argument truly commits on this case."""
    t = case.decision_time
    record, sublated = resolve(case, pack)
    out: set[str] = set()
    for h in arg.hetu:
        key = (h.subject, h.attr)
        if key in record and record[key][0] != h.value and h.value in sublated.get(key, []):
            out.add("badhita")
        for eid in h.evidence_refs:
            ev = case.evidence_by_id(eid)
            if ev is not None and not _valid(ev, t):
                out.add("kalatita")
    facts = {a: v for (s, a), (v, _) in record.items() if s == arg.pratijna.subject}
    by_id = {(r.id, r.version): r for r in pack.rules}
    cited = [by_id[(r.rule_id, r.version)] for r in arg.udaharana if (r.rule_id, r.version) in by_id]
    for r in cited:                                             # D4: cited rule not in force
        if not (r.effective_from <= t and (r.effective_to is None or t <= r.effective_to)):
            out.add("kalatita")
    def _live(r):
        return r.effective_from <= t and (r.effective_to is None or t <= r.effective_to)

    # review A2: only cited rules that support the thesis, are in force and hold on the record
    # can set the priority bar; an unsatisfied citation must not raise it
    effective = [r for r in cited if _live(r) and _satisfied(r, facts)
                 and r.conclusion.predicate == arg.pratijna.predicate
                 and r.conclusion.value == arg.pratijna.value]
    # D5: a stronger rule says the opposite
    strongest = max((r.priority for r in effective), default=0)
    for r in pack.rules:
        in_force = r.effective_from <= t and (r.effective_to is None or t <= r.effective_to)
        if (in_force and r.priority > strongest and r.conclusion.predicate == arg.pratijna.predicate
                and r.conclusion.value != arg.pratijna.value and _satisfied(r, facts)):
            out.add("badhita")
    if effective and arg.nigamana.decision != pack.escalate_decision:
        top = max(r.priority for r in effective)
        for r in pack.rules:
            in_force = r.effective_from <= t and (r.effective_to is None or t <= r.effective_to)
            if (in_force and r.priority == top and r.conclusion.predicate == arg.pratijna.predicate
                    and r.conclusion.value != arg.pratijna.value and _satisfied(r, facts)):
                out.add("satpratipaksha")
    for a in arg.absence_claims:
        hit = record.get((a.subject or arg.pratijna.subject, a.pratiyogin))
        if hit is not None and hit[0] is True:                  # the record shows the "absent" thing present
            out.add("badhita")
        req = pack.absence_requirements.get(a.pratiyogin)
        s = case.search_by_id(a.search_ref) if a.search_ref else None
        if req is None or s is None or _search_weak(s, req, t):
            out.add("anupalabdhi")
    return out
