"""AML agent on the OpenAI Agents SDK, calling the verifier through MCP (stdio), the same way any
MCP-capable runtime would. Run: python examples/agents/openai_agents_aml.py  (pip install openai-agents)
"""
from __future__ import annotations

import asyncio
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from agents import Agent, Runner, Usage  # noqa: E402
from agents.items import ModelResponse  # noqa: E402
from agents.mcp import MCPServerStdio  # noqa: E402
from agents.models.interface import Model  # noqa: E402
from common import SYSTEM, ScriptedPolicy, mcp_command, verdict_of  # noqa: E402
from openai.types.responses import ResponseFunctionToolCall, ResponseOutputMessage, ResponseOutputText  # noqa: E402


class ScriptedModel(Model):
    """Offline stand-in for the LLM; emits real function-call items the SDK executes."""

    def __init__(self):
        self.policy, self.n = ScriptedPolicy("aml"), 0

    async def get_response(self, system_instructions, input, model_settings, tools, output_schema,
                           handoffs, tracing, *, previous_response_id=None, conversation_id=None,
                           prompt=None):
        last = None
        if isinstance(input, list):
            outs = [i for i in input if isinstance(i, dict) and i.get("type") == "function_call_output"]
            last = verdict_of(outs[-1]["output"]) if outs else None
        kind, payload = self.policy.next(last)
        self.n += 1
        if kind == "verify":
            item = ResponseFunctionToolCall(type="function_call", call_id=f"call_{self.n}",
                                            name="verify_decision", arguments=json.dumps(payload))
        else:
            item = ResponseOutputMessage(id=f"m{self.n}", type="message", role="assistant", status="completed",
                                         content=[ResponseOutputText(type="output_text", text=payload,
                                                                     annotations=[])])
        return ModelResponse(output=[item], usage=Usage(), response_id=f"r{self.n}")

    def stream_response(self, *a, **k):  # not used
        raise NotImplementedError


async def run(audit_path: str) -> dict:
    async with MCPServerStdio(params=mcp_command(audit_path), cache_tools_list=True) as srv:
        agent = Agent(name="aml-investigator", instructions=SYSTEM, model=ScriptedModel(),
                      mcp_servers=[srv])
        res = await Runner.run(agent, "Investigate case aml-h3 and decide whether to file a SAR.")
    verdicts = [verdict_of(i.output)
                for i in res.new_items if i.type == "tool_call_output_item"]
    return {"verdicts": verdicts, "final": res.final_output}


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as d:
        print(asyncio.run(run(str(Path(d) / "audit.jsonl"))))
