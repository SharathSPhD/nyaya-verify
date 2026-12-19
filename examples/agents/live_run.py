"""Run LangGraph, OpenAI Agents SDK and AutoGen with a LIVE model against the verifier.

    python examples/agents/live_run.py --framework langgraph|openai|autogen --cases 2 --model haiku

Cases: the AML example plus one finsynth screening alert. Output: JSON lines of per-case stats.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from live_llm import LiveDecider  # noqa: E402

from nyaya_verify.sdk import Nyaya  # noqa: E402


def pick_cases(n: int) -> list[tuple[str, dict]]:
    from common import load
    items = [("aml", load("aml")[0])]
    try:
        from nyaya_verify.connectors.finsynth import FinsynthDataset
        ds = FinsynthDataset()
        items.append(("screening", next(ds.cases("screening", limit=1)).case.model_dump(mode="json")))
        items.append(("aml", next(ds.cases("aml", limit=1)).case.model_dump(mode="json")))
    except Exception:  # noqa: BLE001
        pass
    return items[:n]


# ----------------------------------------------------------------------------- LangGraph
def run_langgraph(nyaya, domain, case, llm, model):
    from typing import TypedDict

    from langgraph.graph import END, StateGraph

    class S(TypedDict, total=False):
        act: dict

    dec = LiveDecider(nyaya, domain, case, llm, model)

    def agent(s):
        return {"act": dec.next_action()}

    def verify(s):
        v = nyaya.verify(domain, case, s["act"]["argument"], "json")
        d = v.to_dict()
        d["feedback"] = v.feedback() if v.repairable else ""
        dec.observe(d)
        return {}

    g = StateGraph(S)
    g.add_node("agent", agent)
    g.add_node("verify", verify)
    g.set_entry_point("agent")
    g.add_conditional_edges("agent", lambda s: "verify" if s["act"].get("action") == "verify" else "end",
                            {"verify": "verify", "end": END})
    g.add_edge("verify", "agent")
    g.compile().invoke({})
    return dec.stats.summary()


# ----------------------------------------------------------------------------- OpenAI Agents SDK
def run_openai(nyaya, domain, case, llm, model):
    from agents import Agent, Runner, Usage
    from agents.items import ModelResponse
    from agents.mcp import MCPServerStdio
    from agents.models.interface import Model
    from common import mcp_command, verdict_of
    from openai.types.responses import (ResponseFunctionToolCall, ResponseOutputMessage,
                                        ResponseOutputText)

    dec = LiveDecider(nyaya, domain, case, llm, model)

    class LiveModel(Model):
        n = 0
        seen = 0

        async def get_response(self, system_instructions, input, model_settings, tools, output_schema,
                               handoffs, tracing, *, previous_response_id=None, conversation_id=None,
                               prompt=None):
            outs = [i for i in input if isinstance(i, dict) and i.get("type") == "function_call_output"] \
                if isinstance(input, list) else []
            for o in outs[self.seen:]:
                raw = o["output"]
                text = "".join(p.get("text", "") for p in raw) if isinstance(raw, list) else str(raw)
                try:
                    dec.observe(json.loads(text))
                except Exception:  # noqa: BLE001
                    dec.stats.errors.append("unparseable tool output")
            self.seen = len(outs)
            act = await asyncio.to_thread(dec.next_action)
            LiveModel.n += 1
            if act.get("action") == "verify":
                item = ResponseFunctionToolCall(type="function_call", call_id=f"c{self.n}",
                                                name="verify_decision",
                                                arguments=json.dumps({"domain": domain, "case": case,
                                                                      "argument": act["argument"]}))
            else:
                item = ResponseOutputMessage(id=f"m{self.n}", type="message", role="assistant",
                                             status="completed", content=[ResponseOutputText(
                                                 type="output_text", text=json.dumps(act), annotations=[])])
            return ModelResponse(output=[item], usage=Usage(), response_id=f"r{self.n}")

        def stream_response(self, *a, **k):
            raise NotImplementedError

    async def go():
        with tempfile.TemporaryDirectory() as d:
            async with MCPServerStdio(params=mcp_command(str(Path(d) / "a.jsonl"))) as srv:
                ag = Agent(name="live", instructions="fincrime investigator", model=LiveModel(),
                           mcp_servers=[srv])
                await Runner.run(ag, "Decide the case.", max_turns=12)
    asyncio.run(go())
    return dec.stats.summary()


# ----------------------------------------------------------------------------- AutoGen
def run_autogen(nyaya, domain, case, llm, model):
    from autogen_agentchat.agents import AssistantAgent
    from autogen_core import FunctionCall
    from autogen_core.models import CreateResult, FunctionExecutionResultMessage, RequestUsage
    from autogen_ext.models.replay import ReplayChatCompletionClient
    from autogen_ext.tools.mcp import McpWorkbench, StdioServerParams
    from common import mcp_command

    dec = LiveDecider(nyaya, domain, case, llm, model)

    class LiveClient(ReplayChatCompletionClient):
        seen = 0
        n = 0

        async def create(self, messages, **kw):
            res = [r for m in messages if isinstance(m, FunctionExecutionResultMessage) for r in m.content]
            for r in res[self.seen:]:
                try:
                    c = r.content
                    c = json.loads(c)[0]["text"] if c.startswith("[") else c
                    dec.observe(json.loads(c))
                except Exception:  # noqa: BLE001
                    dec.stats.errors.append("unparseable tool output")
            self.seen = len(res)
            act = await asyncio.to_thread(dec.next_action)
            self.n += 1
            use = RequestUsage(prompt_tokens=0, completion_tokens=0)
            if act.get("action") == "verify":
                return CreateResult(finish_reason="function_calls", usage=use, cached=False, content=[
                    FunctionCall(id=f"c{self.n}", name="verify_decision", arguments=json.dumps(
                        {"domain": domain, "case": case, "argument": act["argument"]}))])
            return CreateResult(finish_reason="stop", usage=use, cached=False, content=json.dumps(act))

    async def go():
        with tempfile.TemporaryDirectory() as d:
            cmd = mcp_command(str(Path(d) / "a.jsonl"))
            async with McpWorkbench(StdioServerParams(command=cmd["command"], args=cmd["args"])) as wb:
                ag = AssistantAgent("live", model_client=LiveClient(["x"]), workbench=wb,
                                    system_message="fincrime investigator", max_tool_iterations=8)
                await ag.run(task="Decide the case.")
    asyncio.run(go())
    return dec.stats.summary()


RUNNERS = {"langgraph": run_langgraph, "openai": run_openai, "autogen": run_autogen}


def main(argv=None, llm=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--framework", required=True, choices=RUNNERS)
    ap.add_argument("--cases", type=int, default=2)
    ap.add_argument("--model", default="haiku")
    a = ap.parse_args(argv)
    nyaya = Nyaya(plugins=False)
    out = []
    for domain, case in pick_cases(a.cases):
        s = RUNNERS[a.framework](nyaya, domain, case, llm, a.model)
        s.update({"framework": a.framework, "domain": domain, "case_id": case["id"], "model": a.model,
                  "llm": "live claude -p" if llm is None else "FAKE (plumbing test)"})
        out.append(s)
        print(json.dumps(s), flush=True)
    return out


if __name__ == "__main__":
    main()
