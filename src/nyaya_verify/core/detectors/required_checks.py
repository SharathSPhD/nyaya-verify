"""Checks a bank wants on record before a decision is accepted, whatever the agent's argument cites.

The absence detector asks for a search only when an argument relies on finding nothing. A close that rests on other
grounds could otherwise be accepted for a subject nobody ever screened. The pack lists the checks per decision; by
default a missing one is a warning (the verdict is unchanged), and ``required_checks_severity: fault`` holds the case.
"""
from __future__ import annotations

from ..context import VerificationContext
from ..findings import Finding
from .absence import shortfalls

SUBTYPE = "required_check_missing"


def _on_record(ctx: VerificationContext, check: str, subject: str) -> bool:
    """A search for this item on this subject that meets the pack's standard, or a recorded hit (it was looked for)."""
    if any(e.subject == subject and e.facts.get(check) is True for e in ctx.case.evidence):
        return True
    need = ctx.pack.absence_requirements.get(check)          # the same standard the absence detector uses
    return any(s.pratiyogin == check and s.subject == subject and not shortfalls(s, need, ctx.t)
               for s in ctx.case.searches)


def required_checks(ctx: VerificationContext):
    """Outside the configurable detector tiers: the setting that governs it is the pack's."""
    checks = ctx.pack.required_checks.get(ctx.argument.nigamana.decision, [])
    subject = ctx.argument.pratijna.subject
    for check in checks:
        if not _on_record(ctx, check, subject):
            yield Finding("unproven", SUBTYPE, "nigamana",
                          f"no adequate search for {check} on {subject} is on record", (check,),
                          severity=ctx.pack.required_checks_severity)
