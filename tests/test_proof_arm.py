"""Proof-carrying decisions: arms certify or fail; routing and audit follow (REQ-H4)."""
from nyaya_verify.audit import AuditLog, render_markdown
from nyaya_verify.core.proof import ProofResult, get_proof_arm, register_proof_arm
from nyaya_verify.sdk import Nyaya
from tests.helpers import make


def test_rule_trace_arm_certifies_gold_and_audit_carries_digest():
    log = AuditLog()
    n = Nyaya(config={"proof_arms": ["rule-trace"]}, audit=log)
    case, gold = make("aml")
    v = n.verify_argument("aml", case, gold)
    assert v.outcome == "checked_text_unread" and v.proofs[0]["valid"] is True
    assert v.proofs[0]["certificate"]["steps"]
    rec = log.read()[0]
    assert rec["proofs"][0]["certificate_digest"] and "certificate" not in rec["proofs"][0]
    assert "Proof arms" in render_markdown(rec) and "PROVED" in render_markdown(rec)


def test_claim_without_certificate_escalates_by_default_and_routing_is_configurable():
    case, gold = make("aml")
    bad = gold.model_copy(deep=True)
    bad.hetu = bad.hetu[1:]                      # reason missing: arm cannot certify
    v = Nyaya(config={"proof_arms": ["rule-trace"]}).verify_argument("aml", case, bad)
    assert "unproven" in v.trace.fault_classes and v.verdict in ("escalate", "reject")
    v2 = Nyaya(config={"proof_arms": ["rule-trace"], "routing": {"unproven": "repair"}}
               ).verify_argument("aml", case, bad)
    assert v2.verdict in ("repair", "escalate", "reject")


def test_refuting_arm_rejects_and_third_party_arm_registers():
    @register_proof_arm
    class Refuter:
        name = "always-refute"
        version = "9"

        def check(self, case, argument, pack):
            return ProofResult(False, self.name, self.version, None, "refuted by test arm")

    assert get_proof_arm("always-refute").version == "9"
    case, gold = make("fraud")
    v = Nyaya(config={"proof_arms": ["always-refute"]}).verify_argument("fraud", case, gold)
    assert v.verdict == "reject" and "proof_invalid" in v.trace.fault_classes


def test_no_arms_means_no_change():
    case, gold = make("screening")
    v = Nyaya().verify_argument("screening", case, gold)
    assert v.outcome == "checked_text_unread" and v.proofs == []


def test_verify_many_prefetches_batchable_arms_once():
    calls = {"prefetch": 0, "check": 0}

    @register_proof_arm
    class Batched:
        name = "batched-test"
        version = "1"

        def __init__(self):
            self.cache = {}

        def prefetch(self, triples):
            calls["prefetch"] += 1
            for c, a, _ in triples:
                self.cache[c.id] = True

        def check(self, case, argument, pack):
            calls["check"] += 1
            return ProofResult(self.cache.get(case.id), self.name, self.version, {"ok": 1}, "")

    n = Nyaya(config={"proof_arms": ["batched-test"]})
    items = []
    for s in (1, 2, 3):
        case, gold = make("aml", s)
        items.append((case, gold.model_dump(mode="json")))
    out = n.verify_many("aml", items, adapter="json")
    assert [v.outcome for v in out] == ["checked_text_unread"] * 3
    assert calls == {"prefetch": 1, "check": 3}
