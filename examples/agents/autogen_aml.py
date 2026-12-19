"""AML agent on AutoGen (AgentChat): the verifier is exposed via MCP (McpWorkbench over stdio).
Run: python examples/agents/autogen_aml.py   (pip install autogen-agentchat "autogen-ext[mcp]")
"""
from __future__ import annotations

import asyncio
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from autogen_agentchat.agents import AssistantAgent  # noqa: E402
from autogen_core import FunctionCall
from autogen_core.models import CreateResult, RequestUsage  # noqa: E402
from autogen_ext.models.replay import ReplayChatCompletionClient  # noqa: E402
from autogen_ext.tools.mcp import McpWorkbench, StdioServerParams  # noqa: E402
from common import SYSTEM, ScriptedPolicy, mcp_command  # noqa: E402


async def run(audit_path: str) -> dict:
    pol = ScriptedPolicy("aml")
    call = lambda i, arg: CreateResult(  # noqa: E731
        finish_reason="function_calls", usage=RequestUsage(prompt_tokens=0, completion_tokens=0),
        cached=False, content=[FunctionCall(id=f"c{i}", name="verify_decision", arguments=json.dumps(
            {"domain": "aml", "case": pol.case, "argument": arg}))])
    # Replay client: scripted LLM turns (tool call, tool call after feedback, final answer).
    model = ReplayChatCompletionClient([call(1, pol.bad), call(2, pol.good),
                                        f"VERIFIED. Filing SAR for {pol.case['id']}."])
    cmd = mcp_command(audit_path)
    async with McpWorkbench(StdioServerParams(command=cmd["command"], args=cmd["args"])) as wb:
        agent = AssistantAgent("aml_investigator", model_client=model, workbench=wb,
                               system_message=SYSTEM, max_tool_iterations=4)
        res = await agent.run(task="Investigate case aml-h3 and decide whether to file a SAR.")
    verdicts = []
    for m in res.messages:
        for r in getattr(m, "content", []) if m.type == "ToolCallExecutionEvent" else []:
            try:
                verdicts.append(json.loads(json.loads(r.content)[0]["text"])["verdict"]
                                if r.content.startswith("[") else json.loads(r.content)["verdict"])
            except Exception:  # noqa: BLE001
                verdicts.append(None)
    return {"verdicts": verdicts, "final": res.messages[-1].content}


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as d:
        print(asyncio.run(run(str(Path(d) / "audit.jsonl"))))
