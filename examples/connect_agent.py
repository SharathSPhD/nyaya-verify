"""Connect a real model to the verifier: record -> case -> agent decision -> verdict, with repairs (docs/INTEGRATE.md).

    python examples/connect_agent.py aml --url http://localhost:8000/v1 --model MODEL [--record my_record.json]

Any server with the OpenAI chat-completions API and tool calling will do (vLLM, Ollama, LiteLLM, a hosted model: put its
key in OPENAI_API_KEY). No model at hand? examples/agents/replay_server.py replays a recorded decision to test the wiring.
With --shadow PILOT the model's first answer is only recorded (docs/SHADOW_PILOT.md), and no verdict is used. The record is sent to that server, so for real customer data use one you are allowed to use.
"""
import argparse
import json
import os
import urllib.request
from datetime import datetime
from pathlib import Path

from nyaya_verify.adapters.frameworks import openai_tool
from nyaya_verify.audit import AuditLog
from nyaya_verify.builtin import builtin_features
from nyaya_verify.intake import build_cases, contract
from nyaya_verify.sdk import Nyaya

INSTRUCTIONS = """You are a financial-crime analyst. Decide the case and call submit_argument once.
- case_id is the case's id. pratijna: subject = meta.subject, predicate = meta.predicate, value = one the contract lists.
- nigamana.decision is the decision the contract gives for that value.
- udaharana: the rules you rely on, by id and version. Rely only on a rule whose every condition holds.
- hetu: one entry for EVERY condition of each rule you rely on: subject, attr, value and evidence_refs (ids from the case).
- every value keeps its JSON type: true, not "true".
- absence_claims: one for each absence requirement of the contract, with the search_ref of the search that covers it.
- If a rule pointing the other way also holds, list it in rebuttals; its ground is lower_priority,
  conditions_unmet or not_in_force.
- If no rule holds, do not invent one: use the escalate decision.
- Money in the case is in EUR: in any text write amounts as EUR 1,250, never with another currency sign.
  (If your records use another currency, name that one here.)"""


def ask(url: str, model: str, messages: list) -> dict:
    tool = openai_tool()
    body = {"model": model, "messages": messages, "tools": [tool], "temperature": 0, "max_tokens": 4000,
            "tool_choice": {"type": "function", "function": {"name": tool["function"]["name"]}},
            "chat_template_kwargs": {"enable_thinking": False}}
    headers = {"Content-Type": "application/json"}
    if key := os.environ.get("OPENAI_API_KEY"):
        headers["Authorization"] = f"Bearer {key}"
    req = urllib.request.Request(url.rstrip("/") + "/chat/completions", json.dumps(body).encode(), headers)
    for _ in range(2):      # a small model sometimes runs out of tokens instead of finishing the call: ask once more
        with urllib.request.urlopen(req, timeout=300) as r:  # noqa: S310  the operator's own endpoint
            reply = json.load(r)
        if reply["choices"][0]["message"].get("tool_calls"):
            return reply
        print("  no tool call in the reply (finish_reason =", reply["choices"][0].get("finish_reason"), ")")
    return reply


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("domain", help="screening, aml or fraud")
    p.add_argument("--url", required=True)
    p.add_argument("--model", required=True)
    p.add_argument("--record", help="default: the example record of the domain")
    p.add_argument("--audit", help="write the audit log here")
    p.add_argument("--shadow", help="a started pilot directory: record the model's first answer, act on nothing")
    a = p.parse_args(argv)
    record = json.loads(Path(a.record or Path(__file__).parent / a.domain / "record.json").read_text())
    nyaya = Nyaya(audit=AuditLog(a.audit))
    results = []
    for case, skipped in build_cases(record, builtin_features()):     # screening: one case per listed entry
        print(f"case {case.id}")
        for why in skipped:
            print("  left out:", why)
        results.append(run_case(nyaya, a, case))
    return 0 if all(results) else 1


def run_case(nyaya: Nyaya, a, case) -> bool:
    pack = nyaya.pack(a.domain)
    # the agent sees what an analyst would: the facts and searches, not other metadata the record happens to carry
    shown = case.model_dump(mode="json")
    shown["meta"] = {k: v for k, v in shown["meta"].items() if k in ("subject", "predicate")}
    messages = [{"role": "system", "content": INSTRUCTIONS + "\n\nContract:\n" + json.dumps(contract(pack, case.decision_time))},
                {"role": "user", "content": "Case:\n" + json.dumps(shown)}]

    def decide(_case):
        return ask(a.url, a.model, messages)

    def revise(_case, previous, verification):
        said = previous["choices"][0]["message"]
        calls = said.get("tool_calls") or []
        messages.append({"role": "assistant", "content": said.get("content") or "", "tool_calls": calls})
        messages.extend({"role": "tool", "tool_call_id": c["id"], "content": verification.feedback()} for c in calls)
        if not calls:
            messages.append({"role": "user", "content": verification.feedback()})
        return ask(a.url, a.model, messages)

    if a.shadow:
        from nyaya_verify.shadow import ShadowPilot
        ShadowPilot(a.shadow).observe(case, decide(case), "openai-tools")
        print("recorded in the shadow pilot")
        return True
    attempts = nyaya.run(a.domain, case, decide, revise, adapter="openai-tools")
    for i, v in enumerate(attempts, 1):
        print(f"attempt {i}: {v.verdict}  decision={v.argument.nigamana.decision or '(none read)'}")
        if not v.accepted:
            print(v.feedback())
    last = attempts[-1]
    print("RESULT:", "verified" if last.accepted else "not verified: send to a person", f"({datetime.now():%H:%M:%S})")
    return last.accepted


if __name__ == "__main__":
    raise SystemExit(main())
