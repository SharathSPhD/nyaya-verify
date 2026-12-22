"""Issue 655: a caller must not be able to pick a pack the operator did not enable."""
import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from nyaya_verify.builtin import DEFAULT_PACKS, builtin_names
from nyaya_verify.mcp_server import McpServer
from nyaya_verify.sdk import Nyaya
from nyaya_verify.server import make_app

EXAMPLE = Path(__file__).parents[1] / "examples/screening"
CASE = json.loads((EXAMPLE / "case.json").read_text())
ARGUMENT = json.loads((EXAMPLE / "argument_good.json").read_text())
OPT_IN = sorted(set(builtin_names()) - set(DEFAULT_PACKS))


def test_only_the_three_default_packs_are_registered():
    assert Nyaya().domains() == ["aml", "fraud", "screening"] == sorted(DEFAULT_PACKS)
    assert "screening_exact_date" in OPT_IN          # ships in both trees; other opt-in packs may not


@pytest.mark.parametrize("name", OPT_IN)
def test_a_caller_cannot_select_an_opt_in_pack(name):
    with pytest.raises(KeyError, match="operator enables"):
        Nyaya().verify(name, {**CASE, "domain": name}, ARGUMENT)


def test_nor_over_rest_or_mcp():
    server = make_app(Nyaya(), port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}/v1/verify/screening_exact_date"
        body = json.dumps({"case": {**CASE, "domain": "screening_exact_date"}, "output": ARGUMENT}).encode()
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(urllib.request.Request(url, body), timeout=10)
        assert 400 <= e.value.code < 500
    finally:
        server.shutdown()
        server.server_close()
    reply = McpServer(Nyaya()).handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
        "name": "verify_decision",
        "arguments": {"domain": "screening_exact_date", "case": {**CASE, "domain": "screening_exact_date"}, "argument": ARGUMENT}}})
    assert "accept" not in json.dumps(reply.get("result", {}).get("structuredContent", {}))
    assert "unknown domain" in json.dumps(reply)


def test_the_operator_can_enable_one():
    nyaya = Nyaya()
    nyaya.register("screening_exact_date", "screening_exact_date")
    assert nyaya.verify("screening_exact_date", {**CASE, "domain": "screening_exact_date"}, ARGUMENT).trace.verdict
    nyaya.register("screening", "screening_exact_date")          # or in place of the default, keeping the domain name
    assert nyaya.verify("screening", CASE, ARGUMENT).trace.verdict
