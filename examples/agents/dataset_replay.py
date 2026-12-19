"""Fincrime agents (LangGraph) working through the finsynth dataset in all three domains.

Each case goes agent -> verifier -> (repair loop) -> act or human. The dataset connector is discovered as
a plugin (`nyaya_verify.datasets`). The agent's first attempt is finsynth's own agent output (including
seeded faults) for screening and AML, and the reference argument for fraud (finsynth has no fraud agent
outputs); after a `repair` verdict the scripted agent resubmits the pack's reference argument.
Run: python examples/agents/dataset_replay.py [N per domain]     (needs langgraph)
"""
from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path
from typing import TypedDict

sys.path.insert(0, str(Path(__file__).parent))
from langgraph.graph import END, StateGraph  # noqa: E402

from nyaya_verify.builtin import load_builtin  # noqa: E402
from nyaya_verify.core.model import Case  # noqa: E402
from nyaya_verify.integrations.langgraph import route_after_verification, verification_node  # noqa: E402
from nyaya_verify.sdk import Nyaya  # noqa: E402
from nyaya_verify.synth.gold import build_gold  # noqa: E402


class S(TypedDict, total=False):
    case: dict
    argument: dict
    verdict: str
    feedback: str
    repairs: int
    history: list[str]
    outcome: str


def build_graph(nyaya: Nyaya, domain: str, first: dict, reference: dict | None, case: dict):
    def agent(state: S):
        arg = first if state.get("verdict") is None else (reference or first)
        return {"case": case, "argument": arg}

    inner = verification_node(nyaya, domain, adapter="langgraph", max_repairs=1)

    def verify(state: S):
        out = inner(state)
        return {**out, "history": [*state.get("history", []), out["verdict"]]}

    g = StateGraph(S)
    g.add_node("agent", agent)
    g.add_node("verify", verify)
    g.add_node("act", lambda s: {"outcome": "acted"})
    g.add_node("human", lambda s: {"outcome": "human"})
    g.set_entry_point("agent")
    g.add_edge("agent", "verify")
    g.add_conditional_edges("verify", route_after_verification,
                            {"accept": "act", "repair": "agent", "escalate": "human", "reject": "human"})
    g.add_edge("act", END)
    g.add_edge("human", END)
    return g.compile()


def run(n: int = 10) -> dict:
    nyaya = Nyaya(plugins=True)
    ds = nyaya.dataset("finsynth")
    summary: dict = {}
    for domain in ("screening", "aml", "fraud"):
        pack = load_builtin(domain)
        paths = Counter()
        if domain == "fraud":
            items = [(lc.case, None) for lc in ds.cases("fraud")]
        else:
            items = [(r.case, r.argument) for r in ds.agent_outputs(domain)]
        done = 0
        for case, first in items:
            ref = build_gold(case, pack)
            if first is None:
                first = ref
            if first is None:
                paths["no-reference (pack cannot decide)"] += 1
                continue
            ref_d = ref.model_dump(mode="json") if ref else None
            res = build_graph(nyaya, domain, first.model_dump(mode="json"), ref_d,
                              case.model_dump(mode="json")).invoke({})
            paths[" > ".join(res["history"]) + f" => {res['outcome']}"] += 1
            done += 1
            if done >= n:
                break
        summary[domain] = dict(paths)
    return summary


if __name__ == "__main__":
    for d, p in run(int(sys.argv[1]) if len(sys.argv) > 1 else 10).items():
        print(d)
        for k, v in sorted(p.items(), key=lambda kv: -kv[1]):
            print(f"  {v:3d}  {k}")
