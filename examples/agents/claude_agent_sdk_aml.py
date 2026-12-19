"""AML agent on the Claude Agent SDK with the verifier as an MCP server.

Needs the Claude Code CLI signed in (subscription; no API key handling here):
    pip install claude-agent-sdk && python examples/agents/claude_agent_sdk_aml.py
`options()` is also used offline by tests to check the wiring.
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import SYSTEM, load, mcp_command, verdict_of  # noqa: E402


def options(audit: str | None = None):
    from claude_agent_sdk import ClaudeAgentOptions
    return ClaudeAgentOptions(
        system_prompt=SYSTEM, max_turns=12,
        mcp_servers={"nyaya": {"type": "stdio", **mcp_command(audit)}},
        allowed_tools=["mcp__nyaya__verify_decision", "mcp__nyaya__list_rules", "mcp__nyaya__get_schema"],
        permission_mode="default")


async def run(audit: str | None = None, verbose: bool = True) -> dict:
    """Run the agent live; returns the ordered verifier verdicts and the final text."""
    import json

    from claude_agent_sdk import AssistantMessage, ResultMessage, TextBlock, ToolResultBlock, ToolUseBlock, UserMessage, query
    case, _, _ = load("aml")
    prompt = ("Investigate this AML case and decide whether to file a SAR. Build your argument per "
              "the schema (call get_schema with name=argument if needed), verify it with verify_decision, "
              "and act only on accept.\nCASE JSON:\n" + json.dumps(case))
    verdicts: list[str] = []
    final = ""
    async for msg in query(prompt=prompt, options=options(audit)):
        if isinstance(msg, AssistantMessage):
            for b in msg.content:
                if isinstance(b, ToolUseBlock) and verbose:
                    print(f"  tool_use  {b.name}")
                elif isinstance(b, TextBlock):
                    final = b.text
        elif isinstance(msg, UserMessage) and isinstance(msg.content, list):
            for b in msg.content:
                if isinstance(b, ToolResultBlock):
                    text = b.content if isinstance(b.content, str) else "".join(
                        p.get("text", "") for p in (b.content or []) if isinstance(p, dict))
                    v = verdict_of(text)
                    if v:
                        verdicts.append(v)
                        if verbose:
                            print(f"  verifier  verdict={v}")
        elif isinstance(msg, ResultMessage) and verbose:
            print(f"  result    turns={msg.num_turns} is_error={msg.is_error}")
    return {"verdicts": verdicts, "final": final}


if __name__ == "__main__":
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        print(asyncio.run(run(str(Path(d) / "audit.jsonl"))))
