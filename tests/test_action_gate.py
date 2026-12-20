"""An action tool refuses without an accepted verification for that exact case and decision."""
import pytest

from nyaya_verify.gate import ActionGate, ActionRefused
from nyaya_verify.sdk import Nyaya
from tests.helpers import make, wrong_decision

N = Nyaya()


def setup():
    case, gold = make("aml")
    return case, gold, ActionGate(secret="s3cret")


def test_accept_issues_ticket_and_guarded_action_runs_once():
    case, gold, g = setup()
    v = N.verify_argument("aml", case, gold)
    t = g.issue(v, case)
    done = []
    act = g.guard(lambda cid, dec: done.append((cid, dec)) or "filed")
    assert act(case.id, gold.nigamana.decision, ticket=t) == "filed"
    with pytest.raises(ActionRefused, match="already used"):
        act(case.id, gold.nigamana.decision, ticket=t)
    assert len(done) == 1


def test_no_ticket_means_no_action():
    case, gold, g = setup()
    act = g.guard(lambda cid, dec: "filed")
    with pytest.raises(ActionRefused, match="no verification ticket"):
        act(case.id, gold.nigamana.decision)


def test_non_accepted_verification_gets_no_ticket():
    case, gold, g = setup()
    v = N.verify_argument("aml", case, wrong_decision(gold, N.pack("aml")))
    assert g.issue(v, case) is None


def test_ticket_is_bound_to_case_and_decision_and_signature():
    case, gold, g = setup()
    t = g.issue(N.verify_argument("aml", case, gold), case)
    with pytest.raises(ActionRefused, match="covers"):
        g.authorize(t, case.id, "close_alert_other", consume=False)
    with pytest.raises(ActionRefused, match="covers"):
        g.authorize(t, "other-case", gold.nigamana.decision, consume=False)
    with pytest.raises(ActionRefused, match="invalid"):
        g.authorize(t[:-2] + "00", case.id, gold.nigamana.decision)
    with pytest.raises(ActionRefused, match="invalid"):
        ActionGate(secret="other").authorize(t, case.id, gold.nigamana.decision)


def test_ticket_expires():
    case, gold, _ = setup()
    now = [1000.0]
    g = ActionGate(secret="k", ttl_s=10, clock=lambda: now[0])
    t = g.issue(N.verify_argument("aml", case, gold), case)
    now[0] += 11
    with pytest.raises(ActionRefused, match="expired"):
        g.authorize(t, case.id, gold.nigamana.decision)


def test_mcp_returns_ticket_only_on_accept_when_gated():
    import json

    from nyaya_verify.mcp_server import McpServer
    case, gold, g = setup()
    srv = McpServer(N, gate=g)
    call = {"domain": "aml", "case": json.loads(case.model_dump_json()),
            "argument": json.loads(gold.model_dump_json())}
    out = srv._tool("verify_decision", call)
    assert out["verdict"] == "accept" and g.authorize(out["ticket"], case.id, gold.nigamana.decision)
    bad = srv._tool("verify_decision", {**call, "argument": json.loads(wrong_decision(gold, N.pack("aml")).model_dump_json())})
    assert bad["verdict"] != "accept" and bad["ticket"] is None
