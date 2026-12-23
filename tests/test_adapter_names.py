"""A caller of the network or MCP surface may name a registered adapter, never a module to import."""
import json
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from nyaya_verify.mcp_server import McpServer
from nyaya_verify.platform.service import Platform, make_server
from nyaya_verify.sdk import Nyaya
from nyaya_verify.server import make_app

ROOT = Path(__file__).parents[1]
EX = ROOT / "examples" / "aml"
CASE = json.loads((EX / "case.json").read_text())
OUTPUT = json.loads((EX / "argument_good.json").read_text())
PROBE = "nyaya_probe_adapter:Probe"


@pytest.fixture
def sentinel(tmp_path, monkeypatch):
    """An importable module that leaves a file behind if anything imports it."""
    flag = tmp_path / "imported"
    (tmp_path / "nyaya_probe_adapter.py").write_text(
        f"open({str(flag)!r}, 'w').close()\nclass Probe:\n    name = 'probe'\n")
    monkeypatch.syspath_prepend(str(tmp_path))
    yield flag
    sys.modules.pop("nyaya_probe_adapter", None)


def serve(server):
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_address[1]}"


def post(url, body):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"X-API-Key": "k"})
    try:
        r = urllib.request.urlopen(req)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()
    return r.status, r.read().decode()


@pytest.fixture
def rest():
    s = make_app(Nyaya(), port=0, api_key="k")
    yield serve(s)
    s.shutdown()


def body(adapter=PROBE):
    return {"case": CASE, "output": OUTPUT, "adapter": adapter}


def test_rest_verify_does_not_import_a_named_module(rest, sentinel):
    code, text = post(rest + "/v1/verify/aml", body())
    assert not sentinel.exists()
    assert code == 400 and "registered adapter" in text


@pytest.mark.parametrize("where", ["item", "batch"])
def test_rest_batch_does_not_import_a_named_module(rest, sentinel, where):
    item = {"case": CASE, "output": OUTPUT, **({"adapter": PROBE} if where == "item" else {})}
    payload = {"items": [item], **({"adapter": PROBE} if where == "batch" else {})}
    _, text = post(rest + "/v1/verify/aml/batch", payload)
    assert not sentinel.exists()
    assert "registered adapter" in text


def test_mcp_does_not_import_a_named_module(sentinel):
    r = McpServer(Nyaya()).handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
        "name": "verify_decision",
        "arguments": {"domain": "aml", "case": CASE, "argument": OUTPUT, "adapter": PROBE}}})
    assert not sentinel.exists()
    assert r["result"]["isError"] and "registered adapter" in r["result"]["content"][0]["text"]


def test_platform_server_does_not_import_a_named_module(sentinel):
    s = make_server(Platform.from_config(ROOT / "configs" / "platform.yaml"), "127.0.0.1", 0)
    try:
        code, text = post(serve(s) + "/verify/aml", {**body(), "output": {"kind": "json", "payload": OUTPUT}})
    finally:
        s.shutdown()
    assert not sentinel.exists()
    assert code == 400 and "registered adapter" in text


def test_registered_names_still_work_over_rest(rest):
    code, text = post(rest + "/v1/verify/aml", body("json"))
    assert code == 200 and json.loads(text)["outcome"] == "checked_text_unread"


def test_sdk_still_accepts_a_module_path_from_the_operator(sentinel):
    with pytest.raises(Exception):     # the probe is not a usable adapter; what matters is that it loaded
        Nyaya().verify("aml", CASE, OUTPUT, PROBE)
    assert sentinel.exists()
