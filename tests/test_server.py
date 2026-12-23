import json
import threading
import urllib.error
import urllib.request

import pytest

from nyaya_verify.audit import AuditLog
from nyaya_verify.sdk import Nyaya
from nyaya_verify.server import make_app
from tests.helpers import make


@pytest.fixture
def srv():
    n = Nyaya(audit=AuditLog())
    s = make_app(n, port=0, api_key="secret", max_body=50_000)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield n, f"http://127.0.0.1:{s.server_address[1]}"
    s.shutdown()


def call(url, body=None, key="secret", raw=False):
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": f"Bearer {key}"} if key else {})
    try:
        r = urllib.request.urlopen(req)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()
    t = r.read().decode()
    return r.status, t if raw else json.loads(t)


def test_health_open_but_api_needs_key(srv):
    n, u = srv
    assert call(u + "/healthz", key=None)[0] == 200
    assert call(u + "/readyz", key=None)[0] == 200
    assert call(u + "/v1/domains", key=None)[0] == 401
    assert call(u + "/v1/domains")[1]["domains"] == n.domains()


def test_verify_batch_audit_metrics_schema(srv):
    n, u = srv
    case, gold = make("aml")
    body = {"case": case.model_dump(mode="json"), "output": gold.model_dump(mode="json"),
            "adapter": "json"}
    code, d = call(u + "/v1/verify/aml", body)
    assert code == 200 and d["outcome"] == "checked_text_unread" and d["audit"]["hash"] and d["request_id"]
    code, d = call(u + "/v1/verify/aml/batch", {"items": [body, {"case": {}, "output": {}}]})
    assert d["results"][0]["outcome"] == "checked_text_unread" and "error" in d["results"][1]
    assert call(u + "/v1/audit/verify")[1]["ok"] is True
    code, md = call(u + f"/v1/audit/{case.id}?format=md", raw=True)
    assert code == 200 and "Verification record" in md
    assert "nyaya_verifications_total" in call(u + "/metrics", raw=True)[1]
    assert "hetu" in call(u + "/v1/schema/argument")[1]["properties"]


def test_errors_and_limits(srv):
    n, u = srv
    assert call(u + "/v1/verify/aml", {"case": {}, "output": {}})[0] == 400
    assert call(u + "/v1/verify/nope", {})[0] == 404
    assert call(u + "/v1/verify/aml", {"pad": "x" * 60_000})[0] == 413

