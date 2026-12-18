"""Simulated domain agent: gold reasoning plus configurable natural faults and repair skill.

Stands in for a domain copilot when no LLM is available, and calibrates the repair loop.
"""
from __future__ import annotations

import random

from ..core.findings import Finding
from ..core.model import Case
from ..core.pack import DomainPack
from ..synth.faults import OPERATORS
from ..synth.gold import build_gold
from .base import AgentOutput
from .narrative import render_narrative


class SimulatedAgent:
    def __init__(self, pack: DomainPack, error_rates: dict[str, float] | None = None,
                 repair_success: float = 0.8, style: str = "contract", seed: int = 0,
                 name: str | None = None):
        self.pack, self.error_rates = pack, error_rates or {}
        self.repair_success, self.style = repair_success, style
        self.rng = random.Random(seed)
        self.name = name or f"simulated-{pack.name}"

    def _emit(self, arg, meta) -> AgentOutput:
        if self.style == "narrative":
            return AgentOutput(kind="narrative", payload=render_narrative(arg), meta=meta)
        return AgentOutput(kind="contract", payload=arg.model_dump(mode="json"), meta=meta)

    def decide(self, case: Case) -> AgentOutput:
        gold = build_gold(case, self.pack)
        if gold is None:
            raise ValueError(f"case {case.id} is undecidable under pack {self.pack.name}")
        for cls, rate in sorted(self.error_rates.items()):
            if self.rng.random() < rate:
                ops = [fn for n, (c, d, fn) in sorted(OPERATORS.items()) if c == cls]
                self.rng.shuffle(ops)
                for fn in ops:
                    out = fn(case, gold, self.pack, self.rng)
                    if out and out[0].evidence == case.evidence and out[0].searches == case.searches:
                        return self._emit(out[1], {"injected": out[2].operator})
        return self._emit(gold, {"injected": None})

    def revise(self, case: Case, previous: AgentOutput, findings: list[Finding]) -> AgentOutput:
        if self.rng.random() < self.repair_success:
            return self._emit(build_gold(case, self.pack), {"repaired": True})
        return previous
