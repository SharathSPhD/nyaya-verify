"""Public API surface: OpenAPI document, typed HTTP client, plugin listing endpoint."""
import json
import threading
from pathlib import Path

import pytest

from nyaya_verify.audit import AuditLog
from nyaya_verify.client import NyayaClient, NyayaHTTPError
from nyaya_verify.openapi import openapi_spec
from nyaya_verify.sdk import Nyaya
from nyaya_verify.server import make_app

EX = Path(__file__).parents[1] / "examples" / "aml"
read = lambda f: json.loads((EX / f).read_text())


@pytest.fixture
def srv():
    n = Nyaya(audit=AuditLog())
    s = make_app(n, port=0, api_key="k")
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield n, f"http://127.0.0.1:{s.server_address[1]}"
    s.shutdown()


def test_openapi_documents_every_route_and_schema():
    spec = openapi_spec(Nyaya())
    assert spec["openapi"].startswith("3.")
    assert spec["info"]["version"]
    for path in ("/v1/verify/{domain}", "/v1/verify/{domain}/batch", "/v1/domains",
                 "/v1/audit/verify", "/v1/audit/{case_id}", "/v1/plugins", "/healthz"):
        assert path in spec["paths"], path
    comps = spec["components"]["schemas"]
    assert {"Case", "Argument", "Trace", "VerifyRequest", "VerifyResponse"} <= set(comps)
    dom = spec["paths"]["/v1/verify/{domain}"]["post"]["parameters"][0]["schema"]
    assert set(dom["enum"]) == set(Nyaya().domains())
    json.dumps(spec)


def test_openapi_served_without_auth_and_consistent(srv):
    n, u = srv
    c = NyayaClient(u, api_key=None)
    assert c.openapi()["paths"].keys() == openapi_spec(n)["paths"].keys()


def test_client_round_trip_and_feedback(srv):
    n, u = srv
    c = NyayaClient(u, api_key="k")
    assert "aml" in c.domains()
    ok = c.verify("aml", read("case.json"), read("argument_good.json"), adapter="json")
    assert ok.data["outcome"] == "checked_text_unread" and not ok.accepted and not ok.repairable
    bad = c.verify("aml", read("case.json"), read("argument_bad.json"), adapter="json")
    assert bad.repairable and "failed verification" in bad.feedback
    assert c.audit_chain()["ok"] is True


def test_client_errors_are_typed(srv):
    _, u = srv
    with pytest.raises(NyayaHTTPError) as e:
        NyayaClient(u, api_key="wrong").domains()
    assert e.value.status == 401
    with pytest.raises(NyayaHTTPError) as e:
        NyayaClient(u, api_key="k").verify("aml", {"bogus": 1}, {}, adapter="json")
    assert e.value.status == 400


def test_plugins_endpoint(srv):
    _, u = srv
    assert "plugin_api" in NyayaClient(u, api_key="k").plugins()
