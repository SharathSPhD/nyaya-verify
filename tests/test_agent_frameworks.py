"""Sample fincrime agents on real agent frameworks, each calling the verifier inside its loop.

Frameworks are optional: each test skips when its package is absent (CI installs them in a separate job).
The LLM is scripted (offline, deterministic); runtimes, tool plumbing, MCP transport and verifier are real.
Expected trajectory everywhere: flawed argument -> `repair` with typed feedback -> corrected -> `accept`.
"""
import asyncio
import json
import sys
from pathlib import Path

import pytest

AG = Path(__file__).parents[1] / "examples" / "agents"
sys.path.insert(0, str(AG))


def test_langgraph_agent_repairs_then_acts():
    pytest.importorskip("langgraph")
    import langgraph_aml

    from nyaya_verify.audit import AuditLog
    from nyaya_verify.sdk import Nyaya
    log = AuditLog()
    out = langgraph_aml.build(Nyaya(audit=log)).invoke({})
    assert out["history"] == ["repair", "accept"] and out["outcome"].startswith("SAR filed")
    assert log.verify_chain().ok and len(log.read()) == 2


def test_langgraph_agent_over_rest():
    pytest.importorskip("langgraph")
    import threading

    import langgraph_aml

    from nyaya_verify.client import NyayaClient
    from nyaya_verify.sdk import Nyaya
    from nyaya_verify.server import make_app
    n = Nyaya()
    s = make_app(n, port=0, api_key="k")
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        c = NyayaClient(f"http://127.0.0.1:{s.server_address[1]}", "k")
        out = langgraph_aml.build(n, via="rest", client=c).invoke({})
        assert out["history"] == ["repair", "accept"]
    finally:
        s.shutdown()


def test_openai_agents_sdk_agent_via_mcp(tmp_path):
    pytest.importorskip("agents")
    import openai_agents_aml
    log = tmp_path / "audit.jsonl"
    res = asyncio.run(openai_agents_aml.run(str(log)))
    assert res["verdicts"] == ["repair", "accept"] and res["final"].startswith("VERIFIED")
    recs = [json.loads(x) for x in log.read_text().splitlines()]
    assert [r["verdict"] for r in recs] == ["repair", "accept"]


def test_autogen_agent_via_mcp_workbench(tmp_path):
    pytest.importorskip("autogen_agentchat")
    try:
        import autogen_ext.tools.mcp  # noqa: F401  (needs mcp<2)
    except ImportError:
        pytest.skip("autogen-ext MCP support needs mcp<2")
    import autogen_aml
    res = asyncio.run(autogen_aml.run(str(tmp_path / "audit.jsonl")))
    assert res["verdicts"] == ["repair", "accept"] and res["final"].startswith("VERIFIED")


def test_claude_agent_sdk_is_wired_to_the_verifier():
    pytest.importorskip("claude_agent_sdk")
    import claude_agent_sdk_aml
    o = claude_agent_sdk_aml.options("a.jsonl")
    srv = o.mcp_servers["nyaya"]
    assert srv["args"][:2] == ["-m", "nyaya_verify.mcp_server"] and "mcp__nyaya__verify_decision" in o.allowed_tools


@pytest.mark.skipif(not __import__("os").environ.get("NYAYA_LIVE_CLAUDE"),
                    reason="live: set NYAYA_LIVE_CLAUDE=1 with a signed-in Claude Code CLI (uses subscription)")
def test_claude_agent_sdk_live_agent_is_verified_before_acting(tmp_path):
    pytest.importorskip("claude_agent_sdk")
    import claude_agent_sdk_aml
    res = asyncio.run(claude_agent_sdk_aml.run(str(tmp_path / "audit.jsonl"), verbose=False))
    assert res["verdicts"] and res["verdicts"][-1] == "accept", res
    assert [json.loads(x)["verdict"] for x in (tmp_path / "audit.jsonl").read_text().splitlines()] == res["verdicts"]


def test_crewai_agent_via_mcp_adapter(tmp_path):
    pytest.importorskip("crewai")
    pytest.importorskip("crewai_tools")
    import crewai_aml
    log = tmp_path / "audit.jsonl"
    res = crewai_aml.run(str(log))
    assert "verify_decision" in res["tools"]
    assert res["verdicts"] == ["repair", "accept"] and res["final"].startswith("VERIFIED")
    assert [json.loads(x)["verdict"] for x in log.read_text().splitlines()] == ["repair", "accept"]


def test_hermes_discovers_and_calls_the_verifier(tmp_path, monkeypatch):
    """Hermes Agent's own MCP client + tool registry against `nyaya mcp` (no LLM needed)."""
    pytest.importorskip("tools.mcp_tool")
    import shutil
    import subprocess
    if not shutil.which("nyaya"):
        pytest.skip("nyaya not on PATH")
    home = tmp_path / "hermes"
    home.mkdir()
    (home / "config.yaml").write_text((AG / "hermes" / "config.yaml").read_text().replace(
        "/var/lib/nyaya/audit.jsonl", str(tmp_path / "audit.jsonl")))
    env = {**__import__("os").environ, "HERMES_HOME": str(home)}
    r = subprocess.run([sys.executable, str(AG / "hermes" / "hermes_mcp_check.py")], env=env,
                       capture_output=True, text=True, timeout=180)
    assert r.returncode == 0 and "RESULT: PASS" in r.stdout, r.stdout + r.stderr
    assert "mcp__nyaya_verify__verify_decision" in r.stdout


def test_hermes_config_and_claude_code_plugin_manifests_are_valid():
    import yaml
    cfg = yaml.safe_load((AG / "hermes" / "config.yaml").read_text())
    s = cfg["mcp_servers"]["nyaya_verify"]
    assert s["command"] == "nyaya" and s["args"][0] == "mcp" and "verify_decision" in s["tools"]["include"]
    root = Path(__file__).parents[1]
    mp = json.loads((root / ".claude-plugin" / "marketplace.json").read_text())
    pdir = root / mp["plugins"][0]["source"]
    assert json.loads((pdir / ".claude-plugin" / "plugin.json").read_text())["name"] == "nyaya-verify"
    assert json.loads((pdir / ".mcp.json").read_text())["mcpServers"]["nyaya-verify"]["args"][0] == "mcp"
    assert (pdir / "skills" / "verify-fincrime-decision" / "SKILL.md").read_text().startswith("---")
    assert (pdir / "commands" / "verify.md").read_text().startswith("---")


def test_agents_work_through_finsynth_dataset():
    pytest.importorskip("langgraph")
    if not (Path(__file__).parents[1] / "dataset" / "releases" / "v0.1-small").exists():
        pytest.skip("finsynth release not present")
    import dataset_replay

    from nyaya_verify.connectors.finsynth import FinsynthDataset
    from nyaya_verify.sdk import Nyaya
    orig = Nyaya.load_plugins

    def with_ds(self):
        self.register_dataset(FinsynthDataset())
        return orig(self)
    Nyaya.load_plugins = with_ds
    try:
        out = dataset_replay.run(4)
    finally:
        Nyaya.load_plugins = orig
    assert set(out) == {"screening", "aml", "fraud"}
    assert any("acted" in k for k in out["screening"])
