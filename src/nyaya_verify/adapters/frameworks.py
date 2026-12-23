"""Framework adapters: plug common agent stacks in without changing the agent.

Every adapter maps the framework's *native* output shape to the versioned `Argument` claim graph.
The agent's side of the contract is one tool, `submit_argument`, whose input schema is the Argument
JSON Schema (`tool_schema()` / `openai_tool()` / `anthropic_tool()`): the agent calls it with its
reasoning, and the verifier checks it. No framework package is imported (pure data shapes).

  json              a JSON string / dict / ```json fenced block
  openai-tools      OpenAI-style chat message or response: tool_calls[].function.arguments (JSON string)
  anthropic-tools   Claude Messages / Claude Agent SDK content blocks: {type: tool_use, input: {...}}
  langgraph         graph state dict: state[key] holds the argument (dict, JSON, or a tool message)
"""
from __future__ import annotations

import json
import re
from typing import Any

from ..core.model import Argument, Case
from .base import AgentOutput, register_adapter
from .claude import with_surrounding

TOOL_NAME = "submit_argument"
_FENCE = re.compile(r"```(?:json)?\s*(\{.*\})\s*```", re.DOTALL)


def tool_schema() -> dict:
    s = Argument.model_json_schema()
    s.pop("title", None)
    # what a model cannot guess from the types alone: the two places a first integration went wrong (docs/INTEGRATE.md)
    s["$defs"]["Hetu"]["properties"]["value"]["description"] = (
        "The value exactly as the evidence records it, with its JSON type: true, not \"true\"; 3, not \"3\".")
    s["$defs"]["Rebuttal"]["properties"]["ground"]["description"] = (
        "Why the opposing rule loses. One of: lower_priority, conditions_unmet, not_in_force. Not an evidence id.")
    return s


def openai_tool() -> dict:
    return {"type": "function", "function": {
        "name": TOOL_NAME, "parameters": tool_schema(),
        "description": "Submit your decision as a structured argument: thesis, reasons with evidence "
                       "ids, policy rules relied on, rebuttals of opposing rules, absence claims."}}


def anthropic_tool() -> dict:
    return {"name": TOOL_NAME, "input_schema": tool_schema(),
            "description": openai_tool()["function"]["description"]}


def _loads(x: Any) -> dict:
    if isinstance(x, dict):
        return x
    if isinstance(x, str):
        s = x.strip()
        m = _FENCE.search(s)
        try:
            if not m:
                return json.loads(s)
            return with_surrounding(json.loads(m.group(1)), s[:m.start()], s[m.end():])
        except json.JSONDecodeError as e:
            raise ValueError(f"argument is not valid JSON: {e}") from e
    raise ValueError(f"cannot read an argument from {type(x).__name__}")


def _finish(d: dict, case: Case) -> Argument:
    d = dict(d)
    d.setdefault("case_id", case.id)
    return Argument.model_validate(d)


@register_adapter
class JsonAdapter:
    name = "json"

    def to_argument(self, output: AgentOutput, case: Case) -> Argument:
        return _finish(_loads(output.payload), case)


def _find_openai_call(p: Any) -> dict | None:
    if isinstance(p, dict) and "choices" in p:                    # full response
        p = p["choices"][0].get("message", {})
    if isinstance(p, list):                                       # list of messages: last assistant wins
        for m in reversed(p):
            c = _find_openai_call(m)
            if c:
                return c
        return None
    if isinstance(p, dict):
        calls = p.get("tool_calls") or ([p["function_call"]] if p.get("function_call") else [])
        for c in calls:
            fn = c.get("function", c)
            if fn.get("name") == TOOL_NAME:
                return fn
        if p.get("type") == "function_call" and p.get("name") == TOOL_NAME:   # Responses API item
            return p
    return None


@register_adapter
class OpenAIToolsAdapter:
    name = "openai-tools"

    def to_argument(self, output: AgentOutput, case: Case) -> Argument:
        fn = _find_openai_call(output.payload)
        if fn is None:
            raise ValueError(f"no {TOOL_NAME} tool call found in OpenAI-style output")
        return _finish(_loads(fn.get("arguments", fn.get("input"))), case)


def _find_anthropic_block(p: Any) -> dict | None:
    if isinstance(p, dict) and "content" in p:
        p = p["content"]
    if isinstance(p, dict):
        p = [p]
    for b in reversed(p if isinstance(p, list) else []):
        b = b if isinstance(b, dict) else getattr(b, "model_dump", dict)()
        if b.get("type") == "tool_use" and b.get("name") == TOOL_NAME:
            return b
    return None


@register_adapter
class AnthropicToolsAdapter:
    name = "anthropic-tools"

    def to_argument(self, output: AgentOutput, case: Case) -> Argument:
        b = _find_anthropic_block(output.payload)
        if b is None:
            raise ValueError(f"no {TOOL_NAME} tool_use block found in Claude-style output")
        return _finish(_loads(b["input"]), case)


@register_adapter
class LangGraphAdapter:
    """State dict; `meta['key']` (default 'argument') names the field holding the argument. Falls back
    to the last message that looks like an OpenAI/Anthropic tool call."""
    name = "langgraph"

    def to_argument(self, output: AgentOutput, case: Case) -> Argument:
        st = output.payload
        key = output.meta.get("key", "argument")
        if isinstance(st, dict) and key in st:
            return _finish(_loads(st[key]), case)
        msgs = st.get("messages") if isinstance(st, dict) else None
        for m in reversed(msgs or []):
            m = m if isinstance(m, dict) else getattr(m, "model_dump", dict)()
            fn = _find_openai_call(m) or _find_anthropic_block(m)
            if fn:
                return _finish(_loads(fn.get("arguments") or fn.get("input")), case)
        raise ValueError(f"LangGraph state has no {key!r} field and no {TOOL_NAME} tool call")
