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
import os
import sys
from typing import Any

from .adapters.base import caller_adapter_name
from .gate import ApprovalPolicy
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
         "claims": {**_OBJ, "description": ("optional typed claims for your narrative (quantities, accounts, "
                                            "direction, screenings, KYC date), checked against case.meta.ledger; "
                                            "merged into argument.claims")},
         "action_params": {**_OBJ, "description": ("when the server is gated: the exact parameters of the action you "
                                                    "will take as {args: [...], kwargs: {...}} (payee, amount, content hash). The ticket binds them, "
                                                    "and the guarded action refuses different ones")},
         "adapter": {"type": "string", "description": "optional; default 'json'"}}}},
    {"name": "list_domains", "description": "Domains this verifier can check.",
     "inputSchema": {**_OBJ, "properties": {}}},
    {"name": "list_rules",
     "description": "Policy rules (id, version, predicate, conditions, validity window) an argument may cite.",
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


def _tools() -> list[dict]:
    """Tool list for this install."""
    return list(TOOLS)




class McpServer:
    def __init__(self, nyaya: Nyaya, trust_case_ledger: bool = False, gate=None, agent_id: str | None = None):
        self.gate = gate
        # who is asking for the actions, set by the operator (never a tool argument): that login cannot approve them
        self.agent_id = agent_id or os.environ.get("NYAYA_AGENT_ID") or "mcp-agent"
        self.n = nyaya
        # The case comes from the calling agent. A ledger it supplies would let it vouch for its own claims,
        # so meta.ledger is dropped unless the operator vouches that the host fetched the case from the record.
        self.trust_case_ledger = trust_case_ledger

    # ----- tools ------------------------------------------------------------------------
    def _tool(self, name: str, a: dict) -> Any:
        if name == "verify_decision":
            case = a["case"]
            if not self.trust_case_ledger and isinstance(case, dict) and "ledger" in (case.get("meta") or {}):
                case = {**case, "meta": {k: v for k, v in case["meta"].items() if k != "ledger"}}
            arg = a["argument"]
            if a.get("claims") is not None and isinstance(arg, dict):
                arg = {**arg, "claims": a["claims"]}
            v = self.n.verify(a["domain"], case, arg, caller_adapter_name(a.get("adapter")) or "json")
            d = v.to_dict()
            d["feedback"] = v.feedback() if v.repairable else ""
            if self.gate is not None:
                from .core.model import Case
                c = case if isinstance(case, Case) else Case.model_validate(case)
                ap = a.get("action_params")
                d["ticket"] = self.gate.issue(v, c, params=({"args": ap.get("args", []), "kwargs": ap.get("kwargs", {})}
                                                           if isinstance(ap, dict) else None),
                                             requested_by=self.agent_id)
            d["next_step"] = {"accept": "proceed with the decision",
                              "repair": "fix the faults in `feedback` and call verify_decision again",
                              "escalate": "do not act; hand the case to a human reviewer",
                              "reject": "do not act; the argument is unsound, escalate to a human"
                              }[v.verdict]
            if v.accepted:
                policy = self.gate.policy if self.gate is not None else ApprovalPolicy.load()
                region = self.gate.region if self.gate is not None else os.environ.get("NYAYA_REGION")
                d["human_approval_required"] = policy.requires(a["domain"], v.argument.nigamana.decision, region)
                if d["human_approval_required"]:
                    d["next_step"] = "verified and ready for human approval: hand it to a reviewer, do not act yourself"
            return d
        if name == "list_domains":
            return {"domains": self.n.domains()}
        if name == "list_rules":
            p = self.n.pack(a["domain"])
            return {"domain": a["domain"], "rules": [
                {"id": r.id, "version": r.version, "kind": r.kind, "priority": r.priority,
                 "predicate": r.conclusion.predicate, "value": r.conclusion.value,
                 "when": [c.model_dump(mode="json") for c in r.when.all],
                 "effective_from": str(r.effective_from),
                 "effective_to": str(r.effective_to) if r.effective_to else None} for r in p.rules]}
        if name == "get_schema":
            return schemas()[a["name"]]
        if name == "audit_record":
            log = self.n.audit_log
            if log is None:
                raise ValueError("audit log not configured (start the server with --audit PATH)")
            return {"chain_ok": log.verify_chain().ok,
                    "records": log.find(a["case_id"])}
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
            return ok({"tools": _tools()})
        if method == "tools/call":
            name, args = params.get("name"), params.get("arguments") or {}
            if name not in {t["name"] for t in _tools()}:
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


def build(audit: str | None = None, packs: list[str] | None = None, plugins: bool = True,
          trust_case_ledger: bool = False, gate: bool = False) -> McpServer:
    import os

    from .audit import AuditLog
    n = Nyaya(audit=AuditLog(audit, os.environ.get("NYAYA_AUDIT_KEY")) if audit else None,
              plugins=plugins)
    for spec in packs or []:
        name, _, path = spec.partition("=")
        n.register(name, path)
    from .gate import ActionGate
    return McpServer(n, trust_case_ledger, ActionGate(audit_log=n.audit_log) if gate else None)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="nyaya-mcp")
    ap.add_argument("--audit")
    ap.add_argument("--pack", action="append", help="name=path/to/pack.yaml")
    ap.add_argument("--no-plugins", action="store_true")
    ap.add_argument("--trust-case-ledger", action="store_true",
                    help="accept meta.ledger in the case (only if the host fetches the case from the record)")
    ap.add_argument("--gate", action="store_true",
                    help="issue signed single-use action tickets on accept (secret: NYAYA_GATE_SECRET)")
    a = ap.parse_args(argv)
    build(a.audit, a.pack, not a.no_plugins, a.trust_case_ledger, a.gate).serve()


if __name__ == "__main__":
    main()
