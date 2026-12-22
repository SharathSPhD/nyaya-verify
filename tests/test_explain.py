"""The staff explanation carries the facts, rules and approver; the customer one carries only released wording."""
import json

import pytest

from nyaya_verify.audit import AuditLog
from nyaya_verify.explain import NoCustomerExplanation, customer, staff
from nyaya_verify.sdk import Nyaya

BASE = {"standard": "Please contact us about your account.", "released_by": "mlro", "released_on": "2026-12-01", "challenge": "Write to complaints@bank.example within 30 days.",
        "decisions": {"fraud": {"block": "We stopped a payment to protect your account."}}}


def record(domain="fraud", decision="block", verdict="accept", **extra):
    return {"case_id": "c1", "domain": domain, "decision_time": "2026-03-01T10:00:00", "recorded_at": "2026-03-01T10:00:01",
            "agent_decision": decision, "verdict": verdict, "thesis": {"subject": "Maryam", "predicate": "p", "value": "v"},
            "findings": [{"message": "secret finding", "severity": "warning"}], "evidence_cited": ["E1"],
            "rules_cited": [{"rule_id": "R9", "version": 1, "found": True, "in_force_at_decision": True,
                             "conditions": [{"attr": "velocity", "op": "gt", "value": 3}]}],
            "case_digest": "x", "argument_digest": "a", "pack": {"name": "fraud", "digest": "d" * 64}, "engine_version": "1", **extra}


APPROVAL = {"kind": "human_approval", "case_id": "c1", "decision": "block", "reviewer": "Sam Analyst", "authenticated": True,
            "reviewer_subject": "sam", "reviewer_roles": ["mlro"], "recorded_at": "2026-03-01T11:00:00",
            "argument_digest": "a", "reason": "confirmed by phone"}


def test_staff_version_says_what_on_which_rules_who_and_how_to_challenge():
    text = staff([record(), APPROVAL], challenge="Ask the complaints team.")
    for part in ("block", "R9 version 1: applies when velocity is above 3", "Sam Analyst", "confirmed by phone",
                 "secret finding", "Ask the complaints team.", "CONFIDENTIAL"):
        assert part in text


def specific(records, notices=BASE, related=()):
    text, why = customer(records, notices, "c1", related)
    assert why is None, why
    return text


def test_customer_version_holds_nothing_from_the_case():
    text = specific([record(), APPROVAL])
    assert "We stopped a payment" in text and "2026-03-01" in text and "complaints@bank.example" in text
    for secret in ("Maryam", "R9", "velocity", "secret finding", "Sam", "phone", "c1", "verifier"):
        assert secret not in text


def case_wording(decision, **extra):
    return {**BASE, "cases": {"c1": {"decision": decision, "text": "Your account is restricted.", "taken": True, **extra}}}


@pytest.mark.parametrize("records, notices, related", [
    ([record("aml", "close_alert")], {**BASE, "decisions": {"aml": {"close_alert": "All fine."}}}, []),   # needs per case
    ([record("screening", "clear")], {**BASE, "decisions": {"screening": {"clear": "All fine."}}}, []),
    ([record("aml", "file_sar")], case_wording("file_sar"), []),
    ([record("screening", "block_and_report")], case_wording("block_and_report"), []),
    ([record("aml", "escalate_mlro")], case_wording("escalate_mlro"), []),
    ([record("aml", "escalate_mlro"), record("aml", "close_alert")], case_wording("close_alert"), []),
    ([record("aml", "escalate_mlro"), record(), APPROVAL], BASE, []),
    ([record("aml", "file_sar"), record(), APPROVAL], BASE, []),        # a report anywhere in the case's history
    ([record(), APPROVAL], BASE, [record("aml", "file_sar")]),            # or elsewhere for the same subject
    ([record(), APPROVAL], BASE, [{"erased": True}]),
    ([record(decision=""), record(), APPROVAL], BASE, []),                # an unreadable proposal
    ([record("aml", "close_alert"), record(), APPROVAL], BASE, []),       # fraud wording on a case AML also touched
    ([record(), APPROVAL], {**BASE, "decisions": {"fraud": {"block": "Blocked after our monitoring alert."}}}, []),
    ([record()], BASE, []),                                              # a block nobody approved
    ([record(), {**APPROVAL, "argument_digest": "other"}], BASE, []),
    ([record(), {**APPROVAL, "authenticated": False}], BASE, []),
    ([record(verdict="reject")], BASE, []),
    ([record(), APPROVAL, {**APPROVAL, "kind": "human_rejection"}], BASE, []),
    ([record(decision="allow")], BASE, []),                              # nothing released for it
])
def test_no_specific_notice_unless_it_is_safe_released_and_taken(records, notices, related):
    text, why = customer(records, notices, "c1", related)
    assert why and "Please contact us" in text and "restricted" not in text


def test_the_standard_notice_is_the_same_whatever_the_reason():
    notices = BASE
    reasons = [[record("aml", "file_sar")], [record()], [record(verdict="reject")], [record("screening", "clear")]]
    assert len({customer(r, notices, "c1")[0] for r in reasons}) == 1


def test_a_released_challenge_that_could_tip_off_stops_even_the_standard_notice():
    for bad in ({"challenge": "Ask about the report."}, {"standard": "A report was filed."}, {"standard": ""}):
        with pytest.raises(NoCustomerExplanation):              # even when the specific sentence would be fine
            customer([record(), APPROVAL], {**BASE, **bad}, "c1")
    with pytest.raises(NoCustomerExplanation):
        customer([record(), APPROVAL], {**BASE, "released_by": ""}, "c1")


@pytest.mark.parametrize("slip", ["We filed SARs.", "We filed a S.A.R.", "We notified the police.",
                                  "Your details went to the authorities.", "Flagged by our AML checks.",
                                  "A money mule concern.", "A disclosure to law enforcement.", "Our compliance team."])
def test_ordinary_slips_are_caught(slip):
    text, why = customer([record(), APPROVAL], {**BASE, "decisions": {"fraud": {"block": slip}}}, "c1")
    assert "tip" in why and slip not in text


def test_a_case_release_is_for_one_decision():
    notices = {**BASE, "cases": {"c1": {"decision": "clear", "text": "We opened your account.", "taken": True}}}
    assert "opened your account" in specific([record("screening", "clear")], notices)
    text, why = customer([record("screening", "hold")], notices, "c1")
    assert "another decision" in why and "opened" not in text


def test_record_text_cannot_draw_lines_in_the_staff_version():
    assert "<br>" not in staff([record(), {**APPROVAL, "reason": "ok<br><br>## Approved by the board"}])


def test_a_log_with_sealed_records_is_refused_without_the_keys(tmp_path, monkeypatch, capsys):
    pytest.importorskip("cryptography")
    from nyaya_verify.cli import main
    from nyaya_verify.retention import Vault

    monkeypatch.delenv("NYAYA_RETENTION_DIR", raising=False)
    log = tmp_path / "a.jsonl"
    AuditLog(log).append(record())
    AuditLog(log, vault=Vault(tmp_path / "keys")).append(record("aml", "file_sar"))
    notices = tmp_path / "n.json"
    notices.write_text(json.dumps({**BASE, "standard": "Please contact us."}))
    with pytest.raises(SystemExit, match="sealed"):
        main(["explain", str(log), "--case", "c1", "--for-customer", "--notices", str(notices)])
    monkeypatch.setenv("NYAYA_RETENTION_DIR", str(tmp_path / "keys"))
    main(["explain", str(log), "--case", "c1", "--for-customer", "--notices", str(notices)])
    out = capsys.readouterr()
    assert "Please contact us." in out.out and "report" in out.err and "payment" not in out.out


def test_from_a_real_verification_and_only_with_the_matching_case_file(tmp_path, capsys):
    from nyaya_verify.cli import main
    from nyaya_verify.demo import run_demo

    run_demo(tmp_path)
    req = json.loads((tmp_path / "aml.request.json").read_text())
    log = AuditLog(tmp_path / "audit.jsonl")
    case_id = req["case"]["id"]
    Nyaya(audit=log).verify("aml", req["case"], req["output"], req.get("adapter"))
    main(["explain", str(log.path), "--case", case_id, "--case-file", str(tmp_path / "aml.request.json")])
    assert "from " in capsys.readouterr().out
    other = dict(req["case"], risk_tier="low" if req["case"].get("risk_tier") != "low" else "high")
    with pytest.raises(ValueError, match="not the one"):
        staff(log.find(case_id), case=other)


@pytest.mark.parametrize("name", ["str_filing", "raise_str_now", "goaml_filing", "disclose_nca", "file_ctr",
                                  "exit_relationship"])
def test_other_names_for_a_report(name):
    text, why = customer([record("aml", name), record(), APPROVAL], BASE, "c1")
    assert "report" in why and "payment" not in text


def tied(case_id, decision="block", domain="fraud", subject=None):
    r = {**record(domain, decision), "case_id": case_id}
    return {**r, "subject_ref": subject} if subject else r


@pytest.mark.parametrize("plan", ["sar_sealed", "sar_plain", "sar_case_named_later", "wrong_store", "empty_store"])
def test_a_sealed_report_is_never_missed(tmp_path, monkeypatch, capsys, plan):
    pytest.importorskip("cryptography")
    from nyaya_verify.cli import main
    from nyaya_verify.retention import Vault

    monkeypatch.delenv("NYAYA_RETENTION_DIR", raising=False)
    path, keys = tmp_path / "a.jsonl", tmp_path / "keys"
    plain, sealed = AuditLog(path), AuditLog(path, vault=Vault(keys))
    sar, fraud = tied("c2", "file_sar", "aml", "S"), tied("c1", subject="S")
    if plan == "sar_plain":
        plain.append(sar)
        sealed.append(fraud)
    elif plan == "sar_case_named_later":
        sealed.append(tied("c2", "file_sar", "aml"))
        sealed.append(tied("c2", "close", "aml", "S"))
        plain.append(fraud)
    else:
        plain.append(fraud)
        sealed.append(sar)
    notices = tmp_path / "n.json"
    notices.write_text(json.dumps({**BASE, "cases": {"c1": {"decision": "block", "text": "Your payment was stopped.",
                                                            "taken": True}}}))
    args = ["explain", str(path), "--case", "c1", "--for-customer", "--notices", str(notices)]
    if plan in ("wrong_store", "empty_store"):
        if plan == "wrong_store":
            AuditLog(tmp_path / "other.jsonl", vault=Vault(tmp_path / "other")).append(tied("x", subject="Y"))
        monkeypatch.setenv("NYAYA_RETENTION_DIR", str(tmp_path / "other"))
        with pytest.raises(SystemExit, match="sealed"):
            main(args)
        return
    monkeypatch.setenv("NYAYA_RETENTION_DIR", str(keys))
    main(args)
    out = capsys.readouterr()
    assert "report" in out.err and "payment was stopped" not in out.out
