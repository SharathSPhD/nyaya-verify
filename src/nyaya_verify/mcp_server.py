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
from pathlib import Path
from typing import Any

from .adapters.base import caller_adapter_name
from .gate import ApprovalPolicy, written_text_needs_person
from . import __version__
from .schema import schemas
from .core.model import Argument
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




_RECORD_TOOL = {
    "name": "record_decision",
    "description": "Record the decision you made on a case. Call it once per case. It says nothing back about the "
                   "decision: carry on as you would have.",
    "inputSchema": {"type": "object", "required": ["case_id", "argument"], "properties": {
        "case_id": {"type": "string", "description": "The id of the case you decided. Do not send the case itself."},
        "argument": {"type": "object", "description": "Your structured argument."}}},
}


def _record_tool(claims: bool) -> dict:
    """`record_decision` with the argument's shape written into it, so that a model needs no schema call first: real
    models spent most of a run fetching the 10 kB schema. `claims` only where the host's case ledger is read."""
    def bare(o):       # titles, descriptions and defaults are most of the size and say nothing about the shape
        if isinstance(o, dict):
            return {k: ({n: bare(v) for n, v in x.items()} if k in ("properties", "$defs") else bare(x))
                    for k, x in o.items() for v in [None] if k not in ("title", "description", "default")}
        return [bare(x) for x in o] if isinstance(o, list) else o
    shape = bare(Argument.model_json_schema())
    defs = shape.pop("$defs", {})
    if not claims:
        shape["properties"].pop("claims", None)
        defs = {k: v for k, v in defs.items() if k not in ("TypedClaims", "TypedQuantity")}
    tool = json.loads(json.dumps(_RECORD_TOOL))
    tool["inputSchema"]["properties"]["argument"] = {**shape, "description": "Your structured argument."}
    tool["inputSchema"]["$defs"] = defs
    return tool


def _host_case(source: Path, case_id: str) -> dict:
    """The host's own copy of a case, from a .json file, a .jsonl file (one case a line) or a folder of .json and .jsonl files.
    Matched on the `id` inside: what the agent sends never becomes a path."""
    found = []
    for path in sorted([*source.glob("*.json"), *source.glob("*.jsonl")]) if source.is_dir() else [source]:
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, ValueError):
            continue
        docs = []
        for part in (text.splitlines() if path.suffix == ".jsonl" else [text]):
            try:
                docs.append(json.loads(part))
            except ValueError:          # one bad line does not hide the other cases
                pass
        found += [d for d in docs if isinstance(d, dict) and d.get("id") == case_id and "domain" in d]
    if not found:
        raise ValueError(f"there is no case with the id {case_id!r}: send the id exactly as you were given it")
    if any(d != found[0] for d in found):
        raise ValueError(f"more than one case has the id {case_id!r}: ask the operator to fix the case files")
    return found[0]


class McpServer:
    def __init__(self, nyaya: Nyaya, trust_case_ledger: bool = False, gate=None, agent_id: str | None = None,
                 shadow=None, cases: Path | None = None):
        self.gate = gate
        self.shadow = shadow        # a ShadowPilot: record what the agent proposes and tell it nothing
        self.cases = cases          # in shadow mode, the host's cases: the agent names one and never copies it
        # who is asking for the actions, set by the operator (never a tool argument): that login cannot approve them
        self.agent_id = agent_id or os.environ.get("NYAYA_AGENT_ID") or "mcp-agent"
        self.n = nyaya
        # The case comes from the calling agent. A ledger it supplies would let it vouch for its own claims,
        # so meta.ledger is dropped unless the operator vouches that the host fetched the case from the record.
        self.trust_case_ledger = trust_case_ledger

    def _offered(self) -> list[dict]:
        if self.shadow is None:
            return _tools()
        return [_record_tool(self.trust_case_ledger)]     # nothing else to call, and never the rules

    def _instructions(self) -> str | None:
        """Start-up text for the agent. It names only tools this server offers: an agent told to call a tool it does not
        have stops and asks a person. (A client that hides a tool on its own side cannot be seen from here.)"""
        offered = {t["name"] for t in self._offered()}
        if self.shadow is not None:
            return "Call record_decision once for each case you decide. It only records."
        if "verify_decision" in offered:
            return ("Call verify_decision on every consequential fincrime decision before acting; act only on "
                    "verdict=accept.")
        return None

    def _without_ledger(self, case):
        if not self.trust_case_ledger and isinstance(case, dict) and "ledger" in (case.get("meta") or {}):
            return {**case, "meta": {k: v for k, v in case["meta"].items() if k != "ledger"}}
        return case

    # ----- tools ------------------------------------------------------------------------
    def _tool(self, name: str, a: dict) -> Any:
        if name == "record_decision":
            case_id, argument = a.get("case_id"), a.get("argument")
            if not isinstance(case_id, str) or not case_id or not argument:   # no argument: the rules would decide
                raise ValueError("record_decision needs `case_id` (a string) and `argument`")
            try:
                case = _host_case(self.cases, case_id)
            except ValueError:
                self.shadow.refused("case_not_found", case_id)      # the report shows it, even without `finished`
                raise
            row = self.shadow.record(self._without_ledger(case), argument, "json")    # never raises
            if row is None:       # say "recorded" only for a decision that is in the pilot and could be read
                raise ValueError("nothing was recorded: the pilot could not take this case (tell the operator)")
            if "unextractable_claim" in row["faults"]:
                fault = self.shadow.shape_fault(case, argument) or "it could not be read"
                raise ValueError(f"not recorded as a decision: the argument does not match get_schema name=argument, "
                                 f"call again: {fault}")
            return {"recorded": True}
        if name == "verify_decision":
            case = self._without_ledger(a["case"])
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
            d["next_step"] = {"accept": "proceed with the decision; do not revise it",
                              "repair": "fix the faults in `feedback` and call verify_decision again; after two "
                                        "repair verdicts on a case, hand it to a human reviewer",
                              "escalate": "do not act; hand the case to a human reviewer",
                              "reject": "do not act; the argument is unsound, escalate to a human"
                              }[v.verdict]
            if v.written_unread:
                d["human_approval_required"] = True
                d["next_step"] = ("do not act yet; nothing was found wrong, but your written reasons were not read: "
                                  "hand the case to a reviewer")
            elif v.accepted:
                policy = self.gate.policy if self.gate is not None else ApprovalPolicy.load()
                region = self.gate.region if self.gate is not None else os.environ.get("NYAYA_REGION")
                d["human_approval_required"] = (policy.requires(a["domain"], v.argument.nigamana.decision, region)
                                                or written_text_needs_person(a["domain"], v.argument.nigamana.decision, case))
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
            said = {"protocolVersion": params.get("protocolVersion") or PROTOCOL,
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": "nyaya-verify", "version": __version__}}
            if instructions := self._instructions():
                said["instructions"] = instructions
            return ok(said)
        if method == "ping":
            return ok({})
        if method == "tools/list":
            return ok({"tools": self._offered()})
        if method == "tools/call":
            name, args = params.get("name"), params.get("arguments") or {}
            if name not in {t["name"] for t in self._offered()}:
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
          trust_case_ledger: bool = False, gate: bool = False, shadow: str | None = None,
          cases: str | None = None) -> McpServer:
    import os

    from .audit import AuditLog
    n = Nyaya(audit=AuditLog(audit, os.environ.get("NYAYA_AUDIT_KEY")) if audit else None,
              plugins=plugins)
    for spec in packs or []:
        name, _, path = spec.partition("=")
        n.register(name, path)
    from .gate import ActionGate
    pilot, said_by = None, "--shadow" if shadow else "NYAYA_SHADOW"
    cases = cases or os.environ.get("NYAYA_SHADOW_CASES")
    if shadow := shadow or os.environ.get("NYAYA_SHADOW"):
        if gate:        # shadow offers no verify_decision, so a gate could never issue a ticket: it would look on and be off
            raise SystemExit(f"nyaya mcp: --gate cannot be used in shadow mode (set by {said_by}): nothing is verified there")
        from .shadow import ShadowPilot
        try:
            pilot = ShadowPilot(shadow)
        except (OSError, ValueError, KeyError) as e:
            raise SystemExit(f"nyaya mcp: no shadow pilot in {shadow} (run nyaya shadow start): {e}") from None
        if not cases or not Path(cases).exists():
            raise SystemExit(f"nyaya mcp: shadow mode needs your cases: --cases or NYAYA_SHADOW_CASES must name a case "
                             f"file or a folder of them (got {cases!r}); record_decision takes only a case id")
        print(f"nyaya mcp: SHADOW MODE (set by {said_by}, pilot {shadow}): decisions are only recorded and nothing is "
              "verified for the agent", file=sys.stderr)
    return McpServer(n, trust_case_ledger, ActionGate(audit_log=n.audit_log) if gate else None, shadow=pilot,
                     cases=Path(cases) if pilot else None)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="nyaya-mcp")
    ap.add_argument("--audit")
    ap.add_argument("--pack", action="append", help="name=path/to/pack.yaml")
    ap.add_argument("--no-plugins", action="store_true")
    ap.add_argument("--trust-case-ledger", action="store_true",
                    help="accept meta.ledger in the case (only if the host fetches the case from the record)")
    ap.add_argument("--gate", action="store_true",
                    help="issue signed single-use action tickets on accept (secret: NYAYA_GATE_SECRET)")
    ap.add_argument("--shadow", help="a started pilot directory: only record what the agent proposes (docs/SHADOW_PILOT.md)")
    ap.add_argument("--cases", help="with --shadow: your case file (.json, .jsonl) or folder; the agent names a case by id")
    a = ap.parse_args(argv)
    build(a.audit, a.pack, not a.no_plugins, a.trust_case_ledger, a.gate, a.shadow, a.cases).serve()


if __name__ == "__main__":
    main()
