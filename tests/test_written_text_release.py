"""A card `allow` over a record with written text needs a person at every entry point that gives permission to act."""
import json
import threading
import urllib.request
from datetime import datetime

import pytest

from nyaya_verify.audit import AuditLog
from nyaya_verify.builtin import load_builtin, pack_path
from nyaya_verify.core.model import Argument, Case, Evidence, Hetu, Nigamana, Pratijna, RuleRef
from nyaya_verify.gate import ActionGate, ApprovalPolicy, ApprovalRequired, written_text_needs_person
from nyaya_verify.mcp_server import McpServer
from nyaya_verify.sdk import Nyaya
from nyaya_verify.server import make_app

NOTE = "Cardholder rang: my phone was stolen this morning."


def card_release(attributes=None):
    facts = {"new_device": False, "payee_new": False, "three_ds_passed": True}
    rule = next(r for r in load_builtin("fraud").rules if r.id == "FRD-KNOWN")
    case = Case(id="c", domain="fraud", decision_time=datetime(2026, 6, 1), meta={"subject": "A", "predicate": "payment"},
                entities=[{"id": "A", "kind": "account", "attributes": attributes or {}}],
                evidence=[Evidence(id="E1", subject="A", pramana="pratyaksha", source="x", facts=facts,
                                   observed_at=datetime(2026, 6, 1))])
    arg = Argument(case_id="c", pratijna=Pratijna(subject="A", predicate="payment", value="genuine"),
                   hetu=[Hetu(id=f"h{i}", subject="A", attr=c.attr, value=facts[c.attr], evidence_refs=["E1"])
                         for i, c in enumerate(rule.when.all, 1)],
                   udaharana=[RuleRef(rule_id=rule.id, version=rule.version)], nigamana=Nigamana(decision="allow"),
                   narrative="")
    return case, arg


def nyaya():
    return Nyaya(packs={"fraud": str(pack_path("fraud"))})


@pytest.mark.parametrize("attributes,held", [({"note": NOTE}, True), ({"note": "اتصل العميل: سُرق هاتفي"}, True),
                                             ({"merchant_name": "Corner Cafe"}, False), ({}, False)])
def test_gate_holds_a_release_over_written_text_even_with_no_approval_policy(attributes, held, tmp_path):
    case, arg = card_release(attributes)
    v = nyaya().verify_argument("fraud", case, arg)
    assert v.accepted       # the verdict is unchanged: it is permission to act that is held
    assert written_text_needs_person("fraud", "allow", case) is held
    assert written_text_needs_person("fraud", "allow", case.model_dump(mode="json", exclude_unset=True)) is held
    gate = ActionGate(secret="s", approval_policy=ApprovalPolicy.none(), unverified_approvers=True,
                      audit_log=AuditLog(tmp_path / "audit.jsonl"))
    ticket = gate.issue(v, case)
    assert gate.requires_approval(ticket) is held
    act = gate.guard(lambda case_id, decision: "released")
    if not held:
        assert act("c", "allow", ticket=ticket, case=case) == "released"
        return
    with pytest.raises(ApprovalRequired):
        act("c", "allow", ticket=ticket, case=case)
    approval = gate.approve(ticket, "reviewer@example.org", reason="called the cardholder back")
    assert act("c", "allow", ticket=ticket, approval=approval, case=case) == "released"


def test_only_a_card_release_is_held():
    case, _ = card_release({"note": NOTE})
    assert not written_text_needs_person("fraud", "block", case)
    assert not written_text_needs_person("payments", "allow", case)


def test_blocking_guard_holds_it():
    case, arg = card_release({"note": NOTE})
    decide = nyaya().guard("fraud", block=True, approval_policy=ApprovalPolicy.none())(lambda c: arg)
    with pytest.raises(ApprovalRequired):
        decide(case)


@pytest.mark.parametrize("attributes,held", [({"note": NOTE}, True), ({}, False)])
def test_rest_and_mcp_say_a_person_is_needed(attributes, held, tmp_path, monkeypatch):
    policy = tmp_path / "none.json"
    policy.write_text('{"decisions": [], "per_domain": [], "regional": {}}')
    monkeypatch.setenv("NYAYA_APPROVAL_POLICY", str(policy))
    case, arg = card_release(attributes)
    body = {"case": case.model_dump(mode="json", exclude_unset=True), "output": arg.model_dump(mode="json"),
            "adapter": "json"}

    called = McpServer(nyaya()).handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
        "name": "verify_decision", "arguments": {"domain": "fraud", "case": body["case"], "argument": body["output"]}}})
    assert json.loads(called["result"]["content"][0]["text"])["human_approval_required"] is held

    app = make_app(Nyaya(packs={"fraud": str(pack_path("fraud"))}, audit=AuditLog()), port=0, api_key="k")
    threading.Thread(target=app.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{app.server_address[1]}/v1/verify/fraud"
        for path, payload, pick in ((url, body, lambda d: d),
                                    (url + "/batch", {"items": [body]}, lambda d: d["results"][0])):
            req = urllib.request.Request(path, data=json.dumps(payload).encode(), headers={"Authorization": "Bearer k"})
            with urllib.request.urlopen(req) as r:
                assert pick(json.loads(r.read()))["human_approval_required"] is held
    finally:
        app.shutdown()
