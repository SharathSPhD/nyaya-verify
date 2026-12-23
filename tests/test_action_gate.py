"""An action tool refuses without an accepted verification for that exact case and decision."""
import pytest

from nyaya_verify.core.model import Case
from nyaya_verify.gate import ActionGate, ActionRefused, ApprovalPolicy, CaseChanged
from nyaya_verify.sdk import Nyaya
from tests.helpers import make, wrong_decision

N = Nyaya()


@pytest.fixture(autouse=True)
def no_human_step(tmp_path, monkeypatch):
    """These tests are about ticket mechanics; the human approval step has its own (test_human_approval.py)."""
    policy = tmp_path / "approval-none.json"
    policy.write_text('{"decisions": [], "per_domain": [], "regional": {}}')
    monkeypatch.setenv("NYAYA_APPROVAL_POLICY", str(policy))


def setup():
    case, gold = make("aml")
    gold.narrative = ""
    return case, gold, ActionGate(secret="s3cret")


def test_accept_issues_ticket_and_guarded_action_runs_once():
    case, gold, g = setup()
    v = N.verify_argument("aml", case, gold)
    t = g.issue(v, case)
    done = []
    act = g.guard(lambda cid, dec: done.append((cid, dec)) or "filed")
    assert act(case.id, gold.nigamana.decision, ticket=t, case=case) == "filed"
    with pytest.raises(ActionRefused, match="already used"):
        act(case.id, gold.nigamana.decision, ticket=t, case=case)
    assert len(done) == 1


def test_no_ticket_means_no_action():
    case, gold, g = setup()
    act = g.guard(lambda cid, dec: "filed")
    with pytest.raises(ActionRefused, match="no verification ticket"):
        act(case.id, gold.nigamana.decision, case=case)


def test_non_accepted_verification_gets_no_ticket():
    case, gold, g = setup()
    v = N.verify_argument("aml", case, wrong_decision(gold, N.pack("aml")))
    assert g.issue(v, case) is None


def test_ticket_is_bound_to_case_and_decision_and_signature():
    case, gold, g = setup()
    t = g.issue(N.verify_argument("aml", case, gold), case)
    with pytest.raises(ActionRefused, match="covers"):
        g.authorize(t, case.id, "close_alert_other", consume=False, case=case)
    with pytest.raises(ActionRefused, match="covers"):
        g.authorize(t, "other-case", gold.nigamana.decision, consume=False, case=case)
    with pytest.raises(ActionRefused, match="invalid"):
        g.authorize(t[:-1] + ("0" if t[-1] != "0" else "1"), case.id, gold.nigamana.decision, case=case)  # always differs from t
    with pytest.raises(ActionRefused, match="invalid"):
        ActionGate(secret="other").authorize(t, case.id, gold.nigamana.decision, case=case)


def test_ticket_expires():
    case, gold, _ = setup()
    now = [1000.0]
    g = ActionGate(secret="k", ttl_s=10, clock=lambda: now[0])
    t = g.issue(N.verify_argument("aml", case, gold), case)
    now[0] += 11
    with pytest.raises(ActionRefused, match="expired"):
        g.authorize(t, case.id, gold.nigamana.decision, case=case)


def test_mcp_returns_ticket_only_on_accept_when_gated():
    import json

    from nyaya_verify.mcp_server import McpServer
    case, gold, g = setup()
    srv = McpServer(N, gate=g)
    call = {"domain": "aml", "case": json.loads(case.model_dump_json()),
            "argument": json.loads(gold.model_dump_json())}
    out = srv._tool("verify_decision", call)
    assert out["verdict"] == "accept" and g.authorize(out["ticket"], case.id, gold.nigamana.decision, case=case)
    bad = srv._tool("verify_decision", {**call, "argument": json.loads(wrong_decision(gold, N.pack("aml")).model_dump_json())})
    assert bad["verdict"] != "accept" and bad["ticket"] is None


# ---- hardening (review issue 24) ---------------------------------------------------------------
def test_single_use_holds_across_hosts_with_a_shared_store(tmp_path):
    from nyaya_verify.gate import SqliteUsedStore
    case, gold, _ = setup()
    db = str(tmp_path / "used.db")
    verifier = ActionGate(secret="k")
    host_a = ActionGate(secret="k", store=SqliteUsedStore(db))
    host_b = ActionGate(secret="k", store=SqliteUsedStore(db))
    t = verifier.issue(N.verify_argument("aml", case, gold), case)
    host_a.authorize(t, case.id, gold.nigamana.decision, case=case)
    with pytest.raises(ActionRefused, match="already used"):
        host_b.authorize(t, case.id, gold.nigamana.decision, case=case)


def test_per_process_stores_replay_across_hosts_documented_limit():
    case, gold, _ = setup()
    a, b = ActionGate(secret="k"), ActionGate(secret="k")
    t = a.issue(N.verify_argument("aml", case, gold), case)
    a.authorize(t, case.id, gold.nigamana.decision, case=case)
    b.authorize(t, case.id, gold.nigamana.decision, case=case)      # why a shared store or an audience is needed


def test_ticket_bound_to_one_action_host():
    case, gold, _ = setup()
    verifier = ActionGate(secret="k", audience="payments-1")
    t = verifier.issue(N.verify_argument("aml", case, gold), case)
    ActionGate(secret="k", audience="payments-1").authorize(t, case.id, gold.nigamana.decision, case=case)
    with pytest.raises(ActionRefused, match="issued for action host"):
        ActionGate(secret="k", audience="payments-2").authorize(t, case.id, gold.nigamana.decision, case=case)


def test_ticket_binds_action_parameters():
    case, gold, g = setup()
    ok = {"args": ["ACC-1", 500], "kwargs": {}}
    t = g.issue(N.verify_argument("aml", case, gold), case, params=ok)
    sent = []
    act = g.guard(lambda cid, dec, payee, amount: sent.append((payee, amount)) or "paid")
    with pytest.raises(ActionRefused, match="different action parameters"):
        act(case.id, gold.nigamana.decision, "ACC-ATTACKER", 500, ticket=t, case=case)
    with pytest.raises(ActionRefused, match="different action parameters"):
        act(case.id, gold.nigamana.decision, "ACC-1", 90000, ticket=t, case=case)
    assert not sent
    assert act(case.id, gold.nigamana.decision, "ACC-1", 500, ticket=t, case=case) == "paid" and sent == [("ACC-1", 500)]


def test_guard_refuses_unbound_ticket_when_action_has_parameters():
    case, gold, g = setup()
    t = g.issue(N.verify_argument("aml", case, gold), case)
    act = g.guard(lambda cid, dec, payee: "paid")
    with pytest.raises(ActionRefused, match="does not bind"):
        act(case.id, gold.nigamana.decision, "ACC-ANY", ticket=t, case=case)


def test_missing_secret_warns(monkeypatch):
    monkeypatch.delenv("NYAYA_GATE_SECRET", raising=False)
    with pytest.warns(RuntimeWarning, match="no secret"):
        ActionGate()


def test_used_set_is_pruned_after_expiry():
    case, gold, _ = setup()
    now = [1000.0]
    g = ActionGate(secret="k", ttl_s=10, clock=lambda: now[0])
    v = N.verify_argument("aml", case, gold)
    for _ in range(5):
        g.authorize(g.issue(v, case), case.id, gold.nigamana.decision, case=case)
    assert len(g._store) == 5
    now[0] += 11
    g.authorize(g.issue(v, case), case.id, gold.nigamana.decision, case=case)
    assert len(g._store) == 1


def test_mcp_action_params_bind_the_ticket():
    import json

    from nyaya_verify.mcp_server import McpServer
    case, gold, g = setup()
    srv = McpServer(N, gate=g)
    ap = {"args": ["ACC-1", 500], "kwargs": {}}
    out = srv._tool("verify_decision", {"domain": "aml", "case": json.loads(case.model_dump_json()),
                                        "argument": json.loads(gold.model_dump_json()), "action_params": ap})
    act = g.guard(lambda cid, dec, payee, amount: "paid")
    with pytest.raises(ActionRefused):
        act(case.id, gold.nigamana.decision, "ACC-X", 500, ticket=out["ticket"], case=case)
    assert act(case.id, gold.nigamana.decision, "ACC-1", 500, ticket=out["ticket"], case=case) == "paid"


def _changed(case, how):
    d = case.model_dump(mode="json")
    if how == "amount":
        d["evidence"][0]["facts"] = {k: (v + 1 if isinstance(v, int) else v) for k, v in d["evidence"][0]["facts"].items()}
        assert d != case.model_dump(mode="json")
    elif how == "date":
        d["decision_time"] = "2031-01-01T00:00:00"
    elif how == "document":
        d["evidence"] = d["evidence"][:-1]
    elif how == "added row":
        d["evidence"].append({**d["evidence"][0], "id": "arrived-later"})
    elif how == "entity":
        d["entities"] = [*d["entities"], {**d["entities"][0], "id": "someone-else"}]
    return Case.model_validate(d)


@pytest.mark.parametrize("how", ["amount", "date", "document", "added row", "entity"])
def test_a_case_that_changed_after_the_verdict_is_refused(how):
    case, gold, _ = setup()
    g = ActionGate(secret="k", approval_policy=ApprovalPolicy.none())
    t = g.issue(N.verify_argument("aml", case, gold), case)
    with pytest.raises(CaseChanged, match="verify it again"):
        g.authorize(t, case.id, gold.nigamana.decision, case=_changed(case, how))
    assert g.authorize(t, case.id, gold.nigamana.decision, case=case)      # not used up by the refusal


def test_an_unchanged_case_passes_however_it_is_read_and_a_new_verdict_covers_the_new_record():
    case, gold, _ = setup()
    record = {case.id: case.model_dump(mode="json")}
    g = ActionGate(secret="k", approval_policy=ApprovalPolicy.none(), current_case=record.get)
    d = gold.nigamana.decision
    assert g.authorize(g.issue(N.verify_argument("aml", case, gold), case), case.id, d)
    old = g.issue(N.verify_argument("aml", case, gold), case)
    later = _changed(case, "added row")
    record[case.id] = later.model_dump(mode="json")
    with pytest.raises(CaseChanged):
        g.authorize(old, case.id, d)
    again = N.verify_argument("aml", later, gold)
    assert again.accepted
    assert g.authorize(g.issue(again, later), later.id, d)


def test_no_current_record_means_no_action_and_no_ticket_for_another_record():
    case, gold, _ = setup()
    v = N.verify_argument("aml", case, gold)
    g = ActionGate(secret="k", approval_policy=ApprovalPolicy.none())
    with pytest.raises(ActionRefused, match="cannot check"):
        g.authorize(g.issue(v, case), case.id, gold.nigamana.decision)
    gone = ActionGate(secret="k", approval_policy=ApprovalPolicy.none(), current_case=lambda i: {}[i])
    with pytest.raises(ActionRefused, match="cannot read"):
        gone.authorize(gone.issue(v, case), case.id, gold.nigamana.decision)
    with pytest.raises(CaseChanged):
        g.issue(v, _changed(case, "date"))                                 # judged one record, ticket asked for another
    ran = []
    act = g.guard(lambda case_id, decision: ran.append(case_id))
    with pytest.raises(CaseChanged):
        act(case.id, gold.nigamana.decision, ticket=g.issue(v, case), case=_changed(case, "date"))
    assert not ran


def test_the_hosts_own_record_cannot_be_overridden_by_the_callers_copy():
    case, gold, _ = setup()
    record = {case.id: case}
    g = ActionGate(secret="k", approval_policy=ApprovalPolicy.none(), current_case=record.get)
    t = g.issue(N.verify_argument("aml", case, gold), case)
    record[case.id] = _changed(case, "amount")
    ran = []
    act = g.guard(lambda case_id, decision: ran.append(case_id))
    with pytest.raises(CaseChanged):
        act(case.id, gold.nigamana.decision, ticket=t, case=case)          # the old copy, forwarded by a caller
    record.clear()
    with pytest.raises(ActionRefused, match="cannot check"):
        act(case.id, gold.nigamana.decision, ticket=t, case=case)          # the host no longer has the case
    record[case.id] = case
    with pytest.raises(CaseChanged):
        act(case.id, gold.nigamana.decision, ticket=t, case=_changed(case, "date"))
    assert not ran
    act(case.id, gold.nigamana.decision, ticket=t, case=case)
    assert ran == [case.id]
