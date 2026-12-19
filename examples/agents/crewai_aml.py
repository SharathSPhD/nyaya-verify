"""AML agent on CrewAI with the verifier as an MCP tool (crewai-tools `MCPServerAdapter`, stdio).

    pip install crewai "crewai-tools[mcp]" nyaya-verify && python examples/agents/crewai_aml.py

Same convention as the other framework demos: CrewAI's Agent/Task/Crew runtime, its MCP tool adapter
and the verifier are real; the LLM is a deterministic `ScriptedPolicy` so the run is offline and free.
It speaks CrewAI's ReAct text protocol (Thought / Action / Action Input), so CrewAI itself parses the
call, executes the MCP tool and feeds the observation back. Swap `ScriptedLLM` for any real `LLM(...)`
and nothing else changes.
"""
from __future__ import annotations

import json
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parent))
from common import SYSTEM, ScriptedPolicy, mcp_command  # noqa: E402
from crewai import Agent, BaseLLM, Crew, Process, Task  # noqa: E402
from crewai_tools import MCPServerAdapter  # noqa: E402
from mcp import StdioServerParameters  # noqa: E402

VERDICT = re.compile(r'"verdict":\s*"(\w+)"')


def _last_verdict(messages: Any) -> str | None:
    """Verdict in the tool result CrewAI appended to its own last assistant message, if any."""
    if isinstance(messages, str):
        return None
    for m in reversed(messages):
        if m.get("role") == "assistant":
            hits = VERDICT.findall(str(m.get("content", "")))
            return hits[-1] if hits else None
    return None


class ScriptedLLM(BaseLLM):
    """Offline stand-in for the model: flawed argument, then the corrected one after `repair`."""

    policy: Any = None
    tool_name: str = "verify_decision"
    calls: list = []

    def call(self, messages, tools=None, callbacks=None, available_functions=None,
             from_task=None, from_agent=None, response_model=None):
        verdict = _last_verdict(messages)
        kind, payload = self.policy.next(verdict)
        self.calls.append(verdict)
        if kind == "verify":
            return (f"Thought: I must verify this decision before acting.\nAction: {self.tool_name}\n"
                    f"Action Input: {json.dumps(payload)}\n")
        return f"Thought: I now know the final answer\nFinal Answer: {payload}"

    def supports_function_calling(self) -> bool:
        return False

    def get_input_tokens_count(self, messages, tools=None, response_model=None) -> int:
        return 0  # no token accounting for a scripted model (silences CrewAI's estimate warning)


def run(audit_path: str) -> dict:
    params = StdioServerParameters(**mcp_command(audit_path))
    with MCPServerAdapter(params, connect_timeout=60) as tools:
        names = [t.name for t in tools]
        tool = next(t for t in tools if t.name.endswith("verify_decision"))
        llm = ScriptedLLM(model="scripted-aml-policy", policy=ScriptedPolicy("aml"), tool_name=tool.name)
        agent = Agent(role="AML investigator", goal="Decide whether to file a SAR, verified before acting",
                      backstory=SYSTEM, tools=[tool], llm=llm, allow_delegation=False, verbose=False,
                      max_iter=6)
        task = Task(description="Investigate case aml-h3 and decide whether to file a SAR.",
                    expected_output="A one-line decision stating VERIFIED or ESCALATED.", agent=agent)
        out = Crew(agents=[agent], tasks=[task], process=Process.sequential, verbose=False).kickoff()
    return {"tools": names, "verdicts": [v for v in llm.calls if v], "final": str(out)}


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as d:
        print(json.dumps(run(str(Path(d) / "audit.jsonl")), indent=1))
