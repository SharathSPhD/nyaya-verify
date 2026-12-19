"""LangGraph glue without importing langgraph: nodes are plain functions over the state dict.

    g.add_node("agent", agent_node)               # writes state["argument"] and state["case"]
    g.add_node("verify", verification_node(nyaya, "aml"))
    g.add_conditional_edges("verify", route_after_verification,
                            {"accept": "act", "repair": "agent", "escalate": "human", "reject": "human"})
The verify node writes `verdict`, `feedback` (typed repair message for the agent) and `verification`.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any


def verification_node(nyaya, domain: str, adapter: str = "langgraph", key: str = "argument",
                      case_key: str = "case", max_repairs: int = 2) -> Callable[[dict], dict]:
    from ..adapters.base import AgentOutput

    def node(state: dict[str, Any]) -> dict[str, Any]:
        tries = state.get("repairs", 0)
        v = nyaya.verify(domain, state[case_key], AgentOutput(kind="state", payload=state,
                                                              meta={"key": key}), adapter)
        verdict = v.verdict
        if verdict == "repair" and tries >= max_repairs:
            verdict = "escalate"
        return {"verdict": verdict, "feedback": v.feedback() if v.repairable else "",
                "verification": v.to_dict(),
                "repairs": tries + (1 if verdict == "repair" else 0)}
    return node


def route_after_verification(state: dict[str, Any]) -> str:
    return state["verdict"]
