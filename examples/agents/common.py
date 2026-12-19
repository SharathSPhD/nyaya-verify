"""Shared pieces of the framework demos.

The *framework runtimes, tool plumbing and the verifier* in these demos are real. The LLM is replaced
by a deterministic `ScriptedPolicy` so the demos run offline with no API spend and are reproducible in
CI: attempt 1 is a flawed AML argument (cites a rule while omitting a required reason), and after the
verifier's typed feedback the policy resubmits the corrected argument. Swap the model for a real one
and nothing else changes: the verifier tool is what it calls.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).parents[2]
EX = ROOT / "examples"

SYSTEM = ("You are an AML investigator agent. Decide whether to file a SAR. Before acting you MUST call "
          "verify_decision with the case and your structured argument. Act only on verdict=accept; on "
          "repair, fix the cited faults and call it again; on escalate/reject hand the case to a human.")


def load(domain: str = "aml") -> tuple[dict, dict, dict]:
    r = lambda f: json.loads((EX / domain / f).read_text())  # noqa: E731
    return r("case.json"), r("argument_bad.json"), r("argument_good.json")


def mcp_command(audit: str | None = None) -> dict:
    args = ["-m", "nyaya_verify.mcp_server", "--no-plugins"] + (["--audit", audit] if audit else [])
    return {"command": sys.executable, "args": args}


class ScriptedPolicy:
    """Stands in for the LLM: flawed argument first, corrected after a `repair` verdict."""

    def __init__(self, domain: str = "aml"):
        self.case, self.bad, self.good = load(domain)
        self.domain = domain

    def next(self, last_verdict: str | None):
        if last_verdict is None:
            return ("verify", {"domain": self.domain, "case": self.case, "argument": self.bad})
        if last_verdict == "repair":
            return ("verify", {"domain": self.domain, "case": self.case, "argument": self.good})
        if last_verdict == "accept":
            return ("final", f"VERIFIED. Filing SAR for {self.case['id']}.")
        return ("final", f"ESCALATED to human reviewer ({last_verdict}).")


def verdict_of(out) -> str | None:
    """Verdict from a tool output given as JSON text, MCP content blocks, or a list of text parts."""
    try:
        if isinstance(out, str) and out.lstrip().startswith("[{"):
            import ast
            out = ast.literal_eval(out)
        if isinstance(out, dict):
            out = out.get("text", "")
        if isinstance(out, list):
            out = "".join(p.get("text", "") if isinstance(p, dict) else getattr(p, "text", "") for p in out)
        return json.loads(out)["verdict"]
    except Exception:  # noqa: BLE001
        return None
