"""End-to-end example for each domain: verify a good and a faulty agent output, with audit trail.

    python examples/run.py aml            # or screening | fraud
Shows: SDK verify, typed repair feedback, OpenAI-style tool call, hash-chained audit log + report.
"""
import json
import sys
from pathlib import Path

from nyaya_verify.audit import AuditLog, render_markdown
from nyaya_verify.sdk import Nyaya

domain = sys.argv[1] if len(sys.argv) > 1 else "aml"
here = Path(__file__).parent / domain
read = lambda f: json.loads((here / f).read_text())  # noqa: E731

log = AuditLog()                          # in memory; pass a path for a durable, signed log
nyaya = Nyaya(audit=log)
case = read("case.json")

good = nyaya.verify(domain, case, read("argument_good.json"), adapter="json")
print(f"[{domain}] good argument      -> {good.verdict}")

tool_call = nyaya.verify(domain, case, read("openai_message.json"), adapter="openai-tools")
print(f"[{domain}] OpenAI tool call   -> {tool_call.verdict}")

bad = nyaya.verify(domain, case, read("argument_bad.json"), adapter="json")
print(f"[{domain}] argument missing a reason -> {bad.verdict}")
print(bad.feedback())                     # hand this back to the agent to repair

print("audit chain ok:", log.verify_chain().ok, f"({len(log.read())} records)")
print(render_markdown(log.read()[-1]))
