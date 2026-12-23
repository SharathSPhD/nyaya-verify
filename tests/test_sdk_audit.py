"""SDK facade, schema versioning, audit chain (REQ-H1..H3)."""
import json

import pytest

from nyaya_verify.adapters.base import AgentOutput
from nyaya_verify.audit import AuditLog, render_markdown, verify_chain
from nyaya_verify.schema import check_compatible, schemas
from nyaya_verify.sdk import Nyaya
from tests.helpers import make, wrong_decision


def test_builtin_domains_and_accept():
    n = Nyaya()
    assert {"screening", "aml", "fraud"} <= set(n.domains())
    case, gold = make("aml")
    v = n.verify("aml", case, AgentOutput(kind="c", payload=gold.model_dump(mode="json")))
    assert v.outcome == "checked_text_unread" and not v.accepted and v.needs_human      # the gold argument has a narrative


def test_bad_decision_not_accepted_and_feedback_is_typed():
    n = Nyaya()
    case, gold = make("aml")
    v = n.verify_argument("aml", case, wrong_decision(gold, n.pack("aml")))
    assert not v.accepted
    assert "failed verification" in v.feedback()


def test_unknown_domain_message():
    with pytest.raises(KeyError, match="registered"):
        Nyaya().pack("nope")


def test_schema_version_gate():
    check_compatible("1.7")
    with pytest.raises(ValueError):
        check_compatible("2.0")
    assert set(schemas()) - {"claims"} == {"case", "argument", "pack", "trace"}       # claims: private tree only
    case, gold = make("aml")
    assert gold.schema_version == "1.0" and case.schema_version == "1.0"
    bad = gold.model_copy(update={"schema_version": "2.0"})
    with pytest.raises(ValueError):
        Nyaya().verify_argument("aml", case, bad)


def test_register_new_domain_at_runtime(tmp_path):
    from nyaya_verify.packtools import scaffold_pack
    p = tmp_path / "kyb.yaml"
    p.write_text(scaffold_pack("kyb"))
    n = Nyaya(packs={})
    n.register("kyb", p)
    assert n.domains() == ["kyb"]


def test_audit_chain_detects_tampering(tmp_path):
    log = AuditLog(tmp_path / "a.jsonl", key="k")
    n = Nyaya(audit=log)
    for s in (1, 2, 3):
        case, gold = make("aml", s)
        n.verify_argument("aml", case, gold)
    assert log.verify_chain().ok and len(log.read()) == 3
    # a re-opened log continues the same chain
    assert AuditLog(tmp_path / "a.jsonl", key="k").verify_chain().ok
    recs = log.read()
    forged = [dict(recs[0], verdict="accept" if recs[0]["verdict"] != "accept" else "reject"), *recs[1:]]
    assert not verify_chain(forged, "k").ok
    assert not verify_chain(recs[1:], "k").ok            # deleted first record
    assert not verify_chain([recs[0], recs[2], recs[1]], "k").ok   # reordered
    assert not verify_chain(recs, "wrong-key").ok        # signature
    assert recs[0]["rules_cited"] and "payload" not in recs[0]   # digests only by default


def test_audit_markdown_names_rules_and_findings():
    log = AuditLog()
    n = Nyaya(audit=log)
    case, gold = make("screening")
    n.verify_argument("screening", case, wrong_decision(gold, n.pack("screening")))
    md = render_markdown(log.read()[0])
    assert "Verifier verdict" in md and "Policy rules relied on" in md and "Chain:" in md
    json.dumps(log.read()[0])


def test_store_payload_opt_in():
    log = AuditLog()
    n = Nyaya(audit=log, store_payload=True)
    case, gold = make("fraud")
    n.verify_argument("fraud", case, gold)
    assert "payload" in log.read()[0]


def test_hook_and_metrics():
    n = Nyaya()
    seen = []
    n.on_verification(seen.append)
    case, gold = make("aml")
    n.verify_argument("aml", case, gold)
    assert len(seen) == 1
    assert 'nyaya_verifications_total{domain="aml",verdict="escalate"} 1' in n.metrics.render()


def test_guard_repairs_then_escalates():
    n = Nyaya()
    case, gold = make("aml")
    bad = wrong_decision(gold, n.pack("aml")).model_dump(mode="json")
    good = gold.model_dump(mode="json")
    calls = []

    @n.guard("aml", adapter="json", on_escalate=lambda c, a: calls.append(len(a)))
    def agent(c):
        return bad

    out, v = agent(case)
    assert not v.accepted and calls          # never repaired -> human
    n2 = Nyaya()

    @n2.guard("aml", adapter="json")
    def agent2(c):
        return good
    assert agent2(case)[1].outcome == "checked_text_unread"
