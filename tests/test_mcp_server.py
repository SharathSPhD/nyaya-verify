"""MCP server: any MCP host (Claude Code, Claude Desktop, Hermes, Cursor, OpenAI Agents) can call the verifier."""
import json
import os
import subprocess
import sys
from nyaya_verify.mcp_server import McpServer
from nyaya_verify.sdk import Nyaya
from pathlib import Path

SRC = Path(__file__).parents[1] / "src"
EX = Path(__file__).parents[1] / "examples" / "aml"
read = lambda f: json.loads((EX / f).read_text())


class Rpc:
    def __init__(self, *extra):
        self.p = subprocess.Popen([sys.executable, "-m", "nyaya_verify.mcp_server", *extra],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                                  env={**os.environ, "PYTHONPATH": str(SRC)})
        self.i = 0

    def call(self, method, params=None):
        self.i += 1
        self.p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.i, "method": method,
                                       "params": params or {}}) + "\n")
        self.p.stdin.flush()
        return json.loads(self.p.stdout.readline())

    def notify(self, method):
        self.p.stdin.write(json.dumps({"jsonrpc": "2.0", "method": method}) + "\n")
        self.p.stdin.flush()

    def tool(self, tool_name, **args):
        r = self.call("tools/call", {"name": tool_name, "arguments": args})
        return r["result"]

    def close(self):
        self.p.stdin.close()
        self.p.wait(5)


def test_handshake_and_tool_listing():
    s = Rpc()
    try:
        r = s.call("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                  "clientInfo": {"name": "t", "version": "0"}})["result"]
        assert r["serverInfo"]["name"] == "nyaya-verify" and "tools" in r["capabilities"]
        s.notify("notifications/initialized")
        names = {t["name"] for t in s.call("tools/list")["result"]["tools"]}
        assert {"verify_decision", "list_domains", "get_schema", "list_rules"} <= names
        t = next(t for t in s.call("tools/list")["result"]["tools"] if t["name"] == "verify_decision")
        assert set(t["inputSchema"]["required"]) == {"domain", "case", "argument"}
    finally:
        s.close()


def test_verify_decision_accept_and_repair_with_feedback():
    s = Rpc()
    try:
        s.call("initialize", {"protocolVersion": "2025-06-18"})
        ok = s.tool("verify_decision", domain="aml", case=read("case.json"),
                    argument=read("argument_good.json"))
        assert not ok.get("isError") and ok["structuredContent"]["outcome"] == "checked_text_unread"
        bad = s.tool("verify_decision", domain="aml", case=read("case.json"),
                     argument=read("argument_bad.json"))
        sc = bad["structuredContent"]
        assert sc["verdict"] == "repair" and "failed verification" in sc["feedback"]
        assert json.loads(bad["content"][0]["text"])["verdict"] == "repair"
    finally:
        s.close()


def test_errors_are_tool_errors_not_protocol_crashes():
    s = Rpc()
    try:
        s.call("initialize", {"protocolVersion": "2025-06-18"})
        r = s.tool("verify_decision", domain="nope", case={}, argument={})
        assert r["isError"] is True
        assert s.call("tools/call", {"name": "missing", "arguments": {}})["error"]["code"] == -32602
        assert s.call("bogus/method")["error"]["code"] == -32601
        assert s.call("ping")["result"] == {}
        assert s.tool("list_domains")["structuredContent"]["domains"]
    finally:
        s.close()


def test_rules_and_schema_tools():
    s = Rpc()
    try:
        s.call("initialize", {"protocolVersion": "2025-06-18"})
        rules = s.tool("list_rules", domain="aml")["structuredContent"]["rules"]
        assert any(r["id"] == "AML-STRUCT" for r in rules)
        assert "properties" in s.tool("get_schema", name="argument")["structuredContent"]
    finally:
        s.close()


def test_audit_tool_when_log_configured(tmp_path):
    log = tmp_path / "audit.jsonl"
    s = Rpc("--audit", str(log))
    try:
        s.call("initialize", {"protocolVersion": "2025-06-18"})
        s.tool("verify_decision", domain="aml", case=read("case.json"),
               argument=read("argument_good.json"))
        rec = s.tool("audit_record", case_id="aml-h3")["structuredContent"]
        assert rec["chain_ok"] and rec["records"][0]["outcome"] == "checked_text_unread"
    finally:
        s.close()


def test_startup_text_names_only_offered_tools():
    class NoVerify(McpServer):
        def _offered(self):
            return [t for t in super()._offered() if t["name"] != "verify_decision"]

    hello = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}
    assert "verify_decision" in McpServer(Nyaya()).handle(hello)["result"]["instructions"]
    assert "instructions" not in NoVerify(Nyaya()).handle(hello)["result"]
