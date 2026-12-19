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
from common import SYSTEM, load, mcp_command  # noqa: E402


def options(audit: str | None = None):
    from claude_agent_sdk import ClaudeAgentOptions
    return ClaudeAgentOptions(
        system_prompt=SYSTEM, max_turns=8,
        mcp_servers={"nyaya": {"type": "stdio", **mcp_command(audit)}},
        allowed_tools=["mcp__nyaya__verify_decision", "mcp__nyaya__list_rules"], permission_mode="default")


async def main() -> None:
    from claude_agent_sdk import query
    case, _, _ = load("aml")
    prompt = ("Investigate this AML case and decide whether to file a SAR. Build your argument per "
              "the schema from get_schema if needed, verify it, and act only on accept.\n" + str(case))
    async for msg in query(prompt=prompt, options=options(".nyaya/audit.jsonl")):
        print(msg)


if __name__ == "__main__":
    asyncio.run(main())
