"""Bank AI agents for the live arena. Every agent carries a `kind` label that is written into each decision record,
so scripted, simulated-fault and live-LLM decisions can never be confused in the results.

  scripted   deterministic policy follower: the gold argument under the bank's own policy pack, computed from the
             case evidence only (no ground-truth labels). Abstains (-> human queue) when no vyapti rule fires.
  faulty     the same, with seeded argument faults (SimulatedAgent operators). SIMULATED: it exists to measure the
             verification layer's catch rate inside the loop; it is not an AI model.
  llm        a real model through `LLMClient`, one batched call for all cases of a review (and one for repairs).
"""
from __future__ import annotations

import json

import yaml

from ..adapters.base import AgentOutput
from ..adapters.claude import CONTRACT_GUIDED, extract_json
from ..adapters.simulated import SimulatedAgent
from ..core.findings import Finding
from ..core.model import Case
from ..core.pack import DomainPack
from ..synth.gold import build_gold
from .llm import BudgetExhausted, LLMClient, LLMUnavailable

ABSTAIN = "abstain"


class ScriptedAgent:
    kind = "scripted"

    def __init__(self, pack: DomainPack):
        self.pack = pack

    def decide_many(self, cases: list[Case]) -> dict[str, AgentOutput]:
        out = {}
        for c in cases:
            g = build_gold(c, self.pack)
            out[c.id] = AgentOutput(kind="contract", payload=g.model_dump(mode="json"), meta={"agent": self.kind}) if g else \
                AgentOutput(kind=ABSTAIN, payload=None, meta={"agent": self.kind})
        return out

    def revise_many(self, items: list[tuple[Case, AgentOutput, list[Finding]]]) -> dict[str, AgentOutput]:
        return self.decide_many([c for c, _, _ in items])


class FaultyAgent(ScriptedAgent):
    kind = "simulated-faults"

    def __init__(self, pack: DomainPack, error_rates: dict[str, float], repair_success: float = 0.8, seed: int = 0):
        super().__init__(pack)
        self.sim = SimulatedAgent(pack, error_rates, repair_success, seed=seed)

    def decide_many(self, cases):
        out = {}
        for c in cases:
            if build_gold(c, self.pack) is None:
                out[c.id] = AgentOutput(kind=ABSTAIN, payload=None, meta={"agent": self.kind})
            else:
                o = self.sim.decide(c)
                out[c.id] = AgentOutput(kind=o.kind, payload=o.payload, meta={**o.meta, "agent": self.kind})
        return out

    def revise_many(self, items):
        return {c.id: self.sim.revise(c, prev, f) for c, prev, f in items}


def _case_json(c: Case) -> dict:
    return {"case_id": c.id, "decision_time": c.decision_time.isoformat(), "subject": c.meta.get("subject"),
            "predicate": c.meta.get("predicate"), "entities": [e.id for e in c.entities],
            "evidence": [e.model_dump(mode="json") for e in c.evidence],
            "searches": [s.model_dump(mode="json") for s in c.searches]}


class LLMAgent:
    """One batched LLM call per review. Falls back to the scripted agent (recorded per case) when the budget is gone
    or the model is unreachable, so a run never silently mixes the two."""
    def __init__(self, pack: DomainPack, llm: LLMClient, fallback: ScriptedAgent | None = None):
        self.pack, self.llm = pack, llm
        self.fallback = fallback or ScriptedAgent(pack)
        self.system = ("You are an AML investigations copilot at a regulated bank. For EACH case below decide under the "
                       "institution's policy, then justify it as a Navya-Nyaya argument.\n\nPOLICY:\n"
                       + yaml.safe_dump(pack.model_dump(mode="json"), sort_keys=False)
                       + "\n" + CONTRACT_GUIDED.replace("Return ONLY one JSON object", "For each case return one JSON object")
                       + '\nReturn ONLY a JSON list, one object per case in the same order, each with the "case_id".')
        self.kind = "llm"
        self.errors: list[str] = []

    def _batch(self, user: str, cases: list[Case]) -> dict[str, AgentOutput]:
        text = self.llm.complete(self.system, user)
        a, b = text.find("["), text.rfind("]")
        arr = json.loads(text[a:b + 1]) if a >= 0 and b > a else [extract_json(text)]
        by = {str(d.get("case_id")): d for d in arr if isinstance(d, dict)}
        meta = {"agent": f"llm:{self.llm.backend}:{self.llm.model}"}
        return {c.id: AgentOutput(kind="contract", payload=by[c.id], meta=meta) if c.id in by else
                AgentOutput(kind=ABSTAIN, payload=None, meta={**meta, "missing": True}) for c in cases}

    def _guard(self, cases, fn):
        try:
            return fn()
        except (BudgetExhausted, LLMUnavailable, ValueError) as e:
            self.errors.append(f"{type(e).__name__}: {e}"[:200])
            return None

    def decide_many(self, cases):
        if not cases:
            return {}
        user = "CASES:\n" + json.dumps([_case_json(c) for c in cases], indent=1)
        res = self._guard(cases, lambda: self._batch(user, cases))
        return res if res is not None else self.fallback.decide_many(cases)

    def revise_many(self, items):
        if not items:
            return {}
        user = "Your previous arguments were checked by a verifier. Fix each listed fault and return the full corrected JSON list.\n" + json.dumps(
            [{**_case_json(c), "previous": prev.payload, "faults": [f"[{f.hetvabhasa}/{f.subtype}] {f.message}" for f in fs if f.severity == "fault"]}
             for c, prev, fs in items], indent=1)
        res = self._guard([c for c, _, _ in items], lambda: self._batch(user, [c for c, _, _ in items]))
        return res if res is not None else {c.id: prev for c, prev, _ in items}


def make_agent(kind: str, pack: DomainPack, llm: LLMClient | None = None, error_rates: dict | None = None, seed: int = 0):
    if kind == "scripted":
        return ScriptedAgent(pack)
    if kind == "faulty":
        return FaultyAgent(pack, error_rates or {"svarupa_asiddha": 0.15, "kalatita": 0.10, "anupalabdhi": 0.10, "ashraya_asiddha": 0.05}, seed=seed)
    if kind == "llm":
        return LLMAgent(pack, llm or LLMClient())
    raise KeyError(kind)

