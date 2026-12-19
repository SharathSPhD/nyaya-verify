"""MCP server (stdio, JSON-RPC 2.0, stdlib only) exposing the verifier as tools for any agent host.

    nyaya mcp [--audit audit.jsonl] [--pack kyb=packs/kyb.yaml]      # or: python -m nyaya_verify.mcp_server

Tools: verify_decision, list_domains, list_rules, get_schema, audit_record.
Zero third-party dependencies on purpose: it speaks the MCP wire protocol directly, so it works with
every MCP SDK generation (v1 and v2) and every host (Claude Code/Desktop, Hermes Agent, Cursor,
OpenAI Agents SDK MCP, LangChain MCP adapters, AutoGen MCP workbench).
"""
from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from . import __version__
from .schema import schemas
from .sdk import Nyaya

PROTOCOL = "2025-06-18"
_OBJ = {"type": "object"}
TOOLS = [
    {"name": "verify_decision",
     "description": ("Verify a fincrime agent's decision (screening, AML/SAR, fraud) BEFORE acting on it. "
                     "Pass the case and your structured argument (thesis, reasons with evidence ids, "
                     "policy rules relied on, rebuttals, absence claims). Returns verdict "
                     "accept | repair | escalate | reject, typed findings and repair feedback. "
                     "Act only on accept; on repair fix the cited faults and resubmit; otherwise "
                     "hand the case to a human."),
     "inputSchema": {"type": "object", "required": ["domain", "case", "argument"], "properties": {
         "domain": {"type": "string", "description": "screening | aml | fraud | registered domain"},
         "case": {**_OBJ, "description": "Case document (schema: get_schema name=case)"},
         "argument": {**_OBJ, "description": "Argument document (schema: get_schema name=argument)"},
         "adapter": {"type": "string", "description": "optional; default 'json'"}}}},
    {"name": "regtech_screen",
     "description": ("Sanctions/PEP name screening (fuzzy, phonetic, transliteration-aware). Returns hits with "
                     "component scores, a disposition and Evidence documents to attach to your case BEFORE "
                     "calling verify_decision."),
     "inputSchema": {"type": "object", "required": ["name"], "properties": {
         "name": {"type": "string"}, "dob": {"type": "string"}, "country": {"type": "string"},
         "watchlist": {"type": "array", "description": "optional inline entries; default is the server's list"}}}},
    {"name": "regtech_aml",
     "description": ("AML transaction monitoring for one account: structuring, pass-through, fan-in/out, "
                     "velocity, round-trips, layering chains, plus ML score. Returns alerts with txn ids and Evidence."),
     "inputSchema": {"type": "object", "required": ["account", "transactions"], "properties": {
         "account": {"type": "string"}, "monthly_income": {"type": "number"},
         "transactions": {"type": "array", "description": "{id,ts,src,dst,amount,fmt}"}}}},
    {"name": "regtech_fraud",
     "description": "Fraud rules (velocity, amount, device, geo) plus ML score for one event given history.",
     "inputSchema": {"type": "object", "required": ["event"], "properties": {
         "event": {**_OBJ}, "history": {"type": "array"}, "avg_ticket": {"type": "number"}}}},
    {"name": "list_domains", "description": "Domains this verifier can check.",
     "inputSchema": {**_OBJ, "properties": {}}},
    {"name": "list_rules",
     "description": "Policy rules (id, version, predicate, validity window) an argument may cite.",
     "inputSchema": {"type": "object", "required": ["domain"],
                     "properties": {"domain": {"type": "string"}}}},
    {"name": "get_schema", "description": "JSON Schema of case | argument | pack | trace.",
     "inputSchema": {"type": "object", "required": ["name"],
                     "properties": {"name": {"enum": ["case", "argument", "pack", "trace"]}}}},
    {"name": "audit_record",
     "description": "Hash-chained audit records for a case id and the chain's integrity (needs --audit).",
     "inputSchema": {"type": "object", "required": ["case_id"],
                     "properties": {"case_id": {"type": "string"}}}},
]


class McpServer:
    def __init__(self, nyaya: Nyaya):
        self.n = nyaya

    # ----- tools ------------------------------------------------------------------------
    def _tool(self, name: str, a: dict) -> Any:
        if name == "verify_decision":
            v = self.n.verify(a["domain"], a["case"], a["argument"], a.get("adapter") or "json")
            d = v.to_dict()
            d["feedback"] = v.feedback() if v.repairable else ""
            d["next_step"] = {"accept": "proceed with the decision",
                              "repair": "fix the faults in `feedback` and call verify_decision again",
                              "escalate": "do not act; hand the case to a human reviewer",
                              "reject": "do not act; the argument is unsound, escalate to a human"
                              }[v.verdict]
            return d
        if name.startswith("regtech_"):
            from .regtech.api import run
            return run(name[len("regtech_"):], a)
        if name == "list_domains":
            return {"domains": self.n.domains()}
        if name == "list_rules":
            p = self.n.pack(a["domain"])
            return {"domain": a["domain"], "rules": [
                {"id": r.id, "version": r.version, "kind": r.kind, "priority": r.priority,
                 "predicate": r.conclusion.predicate, "value": r.conclusion.value,
                 "effective_from": str(r.effective_from),
                 "effective_to": str(r.effective_to) if r.effective_to else None} for r in p.rules]}
        if name == "get_schema":
            return schemas()[a["name"]]
        if name == "audit_record":
            log = self.n.audit_log
            if log is None:
                raise ValueError("audit log not configured (start the server with --audit PATH)")
            return {"chain_ok": log.verify_chain().ok,
                    "records": [r for r in log.read() if r["case_id"] == a["case_id"]]}
        raise KeyError(name)

    # ----- protocol ---------------------------------------------------------------------
    def handle(self, msg: dict) -> dict | None:
        mid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}
        if mid is None:  # notification
            return None

        def ok(r):
            return {"jsonrpc": "2.0", "id": mid, "result": r}

        def err(code, text):
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": text}}

        if method == "initialize":
            return ok({"protocolVersion": params.get("protocolVersion") or PROTOCOL,
                       "capabilities": {"tools": {"listChanged": False}},
                       "serverInfo": {"name": "nyaya-verify", "version": __version__},
                       "instructions": "Call verify_decision on every consequential fincrime decision "
                                       "before acting; act only on verdict=accept."})
        if method == "ping":
            return ok({})
        if method == "tools/list":
            return ok({"tools": TOOLS})
        if method == "tools/call":
            name, args = params.get("name"), params.get("arguments") or {}
            if name not in {t["name"] for t in TOOLS}:
                return err(-32602, f"unknown tool {name!r}")
            try:
                out = self._tool(name, args)
                return ok({"content": [{"type": "text", "text": json.dumps(out, default=str)}],
                           "structuredContent": json.loads(json.dumps(out, default=str)),
                           "isError": False})
            except Exception as e:  # noqa: BLE001 - tool errors are results, not protocol faults
                return ok({"content": [{"type": "text", "text": f"{type(e).__name__}: {e}"}],
                           "isError": True})
        return err(-32601, f"method not found: {method}")

    def serve(self, fin=sys.stdin, fout=sys.stdout) -> None:
        for line in fin:
            if not line.strip():
                continue
            try:
                resp = self.handle(json.loads(line))
            except json.JSONDecodeError:
                resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
            if resp is not None:
                fout.write(json.dumps(resp) + "\n")
                fout.flush()


def build(audit: str | None = None, packs: list[str] | None = None, plugins: bool = True) -> McpServer:
    import os

    from .audit import AuditLog
    n = Nyaya(audit=AuditLog(audit, os.environ.get("NYAYA_AUDIT_KEY")) if audit else None,
              plugins=plugins)
    for spec in packs or []:
        name, _, path = spec.partition("=")
        n.register(name, path)
    return McpServer(n)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="nyaya-mcp")
    ap.add_argument("--audit")
    ap.add_argument("--pack", action="append", help="name=path/to/pack.yaml")
    ap.add_argument("--no-plugins", action="store_true")
    a = ap.parse_args(argv)
    build(a.audit, a.pack, not a.no_plugins).serve()


if __name__ == "__main__":
    main()
