"""AML agent on LangGraph: agent node -> verifier node -> conditional edge (accept/repair/escalate).

Run: python examples/agents/langgraph_aml.py     (needs `pip install langgraph`)
Uses the native `verification_node` (in-process). `via="rest"` calls a running /v1 server instead.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, TypedDict

sys.path.insert(0, str(Path(__file__).parent))
from common import ScriptedPolicy  # noqa: E402
from langgraph.graph import END, StateGraph  # noqa: E402

from nyaya_verify.audit import AuditLog  # noqa: E402
from nyaya_verify.integrations.langgraph import route_after_verification, verification_node  # noqa: E402
from nyaya_verify.sdk import Nyaya  # noqa: E402


class State(TypedDict, total=False):
    case: dict
    argument: dict
    verdict: str
    feedback: str
    repairs: int
    history: list[str]
    outcome: str


def build(nyaya: Nyaya, via: str = "inproc", client=None):
    policy = ScriptedPolicy("aml")

    def agent(state: State) -> dict[str, Any]:
        _, payload = policy.next(state.get("verdict"))
        return {"case": payload["case"], "argument": payload["argument"]}

    inproc = verification_node(nyaya, "aml", adapter="langgraph")

    def verify(state: State) -> dict[str, Any]:
        if via == "rest":
            v = client.verify("aml", state["case"], state["argument"], adapter="json")
            out = {"verdict": v.verdict, "feedback": v.feedback}
        else:
            out = inproc(state)
        out["history"] = [*state.get("history", []), out["verdict"]]
        return out

    def act(state: State) -> dict:
        return {"outcome": f"SAR filed for {state['case']['id']}"}

    def human(state: State) -> dict:
        return {"outcome": f"routed to human ({state['verdict']})"}

    g = StateGraph(State)
    g.add_node("agent", agent)
    g.add_node("verify", verify)
    g.add_node("act", act)
    g.add_node("human", human)
    g.set_entry_point("agent")
    g.add_edge("agent", "verify")
    g.add_conditional_edges("verify", route_after_verification,
                            {"accept": "act", "repair": "agent", "escalate": "human", "reject": "human"})
    g.add_edge("act", END)
    g.add_edge("human", END)
    return g.compile()


if __name__ == "__main__":
    log = AuditLog()
    final = build(Nyaya(audit=log)).invoke({})
    print("verdicts:", final["history"], "->", final["outcome"], "| audit chain ok:", log.verify_chain().ok)
