"""Baselines (REQ-E3). Each returns True when it flags the item as faulty."""
from __future__ import annotations

from ..core.model import Argument, Case
from ..core.pack import DomainPack
from ..synth.gold import build_gold


def format_only(case: Case, arg: Argument, pack: DomainPack) -> bool:
    """Pramana Tier-1 analogue: flags only when a Nyaya member is missing."""
    return not (arg.pratijna and arg.hetu and arg.udaharana and arg.nigamana.decision)


def outcome_recheck(case: Case, arg: Argument, pack: DomainPack) -> bool:
    """Strong deterministic baseline: re-derive the decision from policy and compare outcomes.

    This is what a rules engine shadowing the agent would do. It cannot see *why* the agent
    decided, so a right answer for a wrong reason passes.
    """
    gold = build_gold(case, pack)
    if gold is None:
        return arg.nigamana.decision != pack.escalate_decision
    return (arg.pratijna.value != gold.pratijna.value
            or arg.nigamana.decision not in (gold.nigamana.decision, pack.escalate_decision))


BASELINES = {"format_only": format_only, "outcome_recheck": outcome_recheck}
