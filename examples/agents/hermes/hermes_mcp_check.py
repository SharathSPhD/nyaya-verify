"""Prove Nous Hermes Agent discovers and calls the Nyaya verifier through its own MCP client.

No LLM and no API key: this drives Hermes' real MCP layer (`tools.mcp_tool.discover_mcp_tools`) and
tool registry (`registry.dispatch`), the same path the agent loop uses when the model emits a tool call.

    pip install "hermes-agent[mcp]" nyaya-verify          # Python 3.11-3.13
    HERMES_HOME=<dir containing config.yaml from this folder> python hermes_mcp_check.py

Exit code 0 only if: tools were discovered, a flawed AML argument returns `repair`, and the corrected
argument returns `accept`.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
EX = ROOT / "examples"


def verdict_of(raw) -> dict:
    d = json.loads(raw) if isinstance(raw, str) else raw
    # Hermes wraps MCP results as {"result": "<tool json text>"}; unwrap if so.
    if isinstance(d, dict) and "verdict" not in d and "result" in d:
        r = d["result"]
        d = json.loads(r) if isinstance(r, str) else r
    return d


def main() -> int:
    from tools.mcp_tool import discover_mcp_tools
    from tools.registry import registry

    names = discover_mcp_tools()
    print("discovered:", sorted(names))
    verify = next((n for n in names if n.endswith("verify_decision")), None)
    if not verify:
        print("FAIL: verify_decision not registered")
        return 1
    case = json.loads((EX / "aml" / "case.json").read_text())
    bad = json.loads((EX / "aml" / "argument_bad.json").read_text())
    good = json.loads((EX / "aml" / "argument_good.json").read_text())
    out = []
    for label, arg in (("bad", bad), ("good", good)):
        v = verdict_of(registry.dispatch(verify, {"domain": "aml", "case": case, "argument": arg}))
        out.append(v["verdict"])
        print(f"{label}: verdict={v['verdict']}", [f"{x.get('hetvabhasa')}/{x.get('subtype')}" for x in v.get("findings", [])])
    ok = out == ["repair", "accept"]
    print("RESULT:", "PASS" if ok else f"FAIL {out}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
