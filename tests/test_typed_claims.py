"""Agents emit typed claims as structured output; the verifier recomputes them from the case ledger."""
import json

from nyaya_verify.adapters.frameworks import anthropic_tool, openai_tool, tool_schema
from nyaya_verify.core.model import TypedClaims
from nyaya_verify.sdk import Nyaya
from tests.helpers import make

N = Nyaya()
LEDGER = {"subject": "S", "kyc_as_of": "2026-01-01", "transactions": [
    {"ts": "t", "src_account": "A", "dst_account": "S", "amount": "100", "payment_format": "wire"},
    {"ts": "t", "src_account": "B", "dst_account": "S", "amount": "50", "payment_format": "wire"},
    {"ts": "t", "src_account": "S", "dst_account": "Z", "amount": "140", "payment_format": "wire"}]}


def run(claims, ledger=LEDGER, narrative="", severity="fault", require=False):
    N.pack("aml").claim_severity = severity
    N.pack("aml").require_claims = require
    case, gold = make()
    case = case.model_copy(deep=True)
    if ledger is not None:
        case.meta["ledger"] = ledger
    arg = gold.model_copy(deep=True)
    arg.claims = TypedClaims.model_validate(claims) if claims is not None else None
    arg.narrative = narrative
    return N.verify_argument("aml", case, arg).trace


def q(**kw):
    return {"quantities": [{"quantity": "sum", "value": 150.0, "scope": "in", **kw}]}


def test_schema_exposes_claims_to_every_tool_shape():
    for s in (tool_schema(), openai_tool()["function"]["parameters"], anthropic_tool()["input_schema"]):
        assert "claims" in json.dumps(s) and "TypedClaims" in json.dumps(s)


def test_true_claims_add_no_findings_and_none_is_a_noop():
    base = run(None)
    t = run(q())
    assert t.verdict == base.verdict and "typed_claims" in t.detectors_run
    assert not [f for f in t.findings if f.subtype == "quantity_mismatch"]


def test_wrong_quantity_is_a_fault_and_routes_to_repair():
    t = run(q(value=999.0))
    assert {f.subtype for f in t.findings} >= {"quantity_mismatch"}
    assert t.verdict in ("repair", "reject", "escalate")


def test_other_claim_kinds():
    kinds = lambda c: {f.subtype for f in run(c).findings}
    assert "account_not_in_case" in kinds({"accounts_cited": ["Q"]})
    assert "direction_wrong" in kinds({"direction": [["Z", "sent"]]})
    assert "screening_not_performed" in kinds({"screenings_clear": ["pep"]})
    assert "kyc_date_wrong" in kinds({"kyc_refreshed": "2024-03-01"})


def test_certainty_is_only_a_warning():
    t = run({"says_certain": True})
    f = [x for x in t.findings if x.subtype == "overclaimed_certainty"]
    assert f and f[0].severity == "warning"


def test_claims_without_a_ledger_cannot_pass_silently():
    t = run(q(), ledger=None)
    assert any(f.subtype == "claims_without_ledger" and f.hetvabhasa == "unproven" for f in t.findings)
    assert t.verdict in ("escalate", "reject")


def test_tipping_off_is_not_checked_by_default():
    t = run(None, narrative="We should inform the customer that a SAR has been filed.")
    assert not any(f.subtype == "tipping_off" for f in t.findings)


def test_tipping_off_in_the_narrative_when_a_pack_asks(monkeypatch):
    monkeypatch.setattr(N.pack("aml"), "tipping_off_warning", True)
    t = run(None, narrative="We should inform the customer that a SAR has been filed.")
    assert any(f.subtype == "tipping_off" for f in t.findings)


def test_mcp_verify_decision_merges_top_level_claims():
    from nyaya_verify.mcp_server import McpServer
    case, gold = make()
    case = case.model_copy(deep=True)
    case.meta["ledger"] = LEDGER
    srv = McpServer(N, trust_case_ledger=True)
    out = srv._tool("verify_decision", {"domain": "aml", "case": json.loads(case.model_dump_json()),
                                        "argument": json.loads(gold.model_dump_json()),
                                        "claims": q(value=999.0)})
    assert any(f["subtype"] == "quantity_mismatch" for f in out["findings"])


def test_default_severity_is_warning_so_unvalidated_checks_cannot_block():
    t = run(q(value=999.0), severity="warning")
    f = [x for x in t.findings if x.subtype == "quantity_mismatch"]
    assert f and f[0].severity == "warning"
    assert "svarupa_asiddha" not in t.fault_classes


def test_omitting_claims_cannot_skip_the_check_when_required():
    assert not any(f.subtype == "claims_required" for f in run(None).findings)
    t = run(None, require=True)
    assert any(f.subtype == "claims_required" and f.hetvabhasa == "unproven" for f in t.findings)
    assert t.verdict in ("escalate", "reject")


def test_mcp_drops_an_agent_supplied_ledger_unless_the_operator_trusts_it():
    from nyaya_verify.mcp_server import McpServer
    case, gold = make()
    case = case.model_copy(deep=True)
    case.meta["ledger"] = LEDGER
    call = {"domain": "aml", "case": json.loads(case.model_dump_json()),
            "argument": json.loads(gold.model_dump_json()), "claims": q(value=999.0)}
    N.pack("aml").claim_severity = "fault"
    out = McpServer(N)._tool("verify_decision", call)
    assert any(f["subtype"] == "claims_without_ledger" for f in out["findings"])
    out = McpServer(N, trust_case_ledger=True)._tool("verify_decision", call)
    assert any(f["subtype"] == "quantity_mismatch" for f in out["findings"])


def test_claims_round_trip():
    from nyaya_verify.core.detectors.claims import from_claims, to_claims
    from nyaya_verify.narrative.claims import Claims, Quantity
    c = Claims(quantities=[Quantity("sum", 1234.5, "in", True, "upper", "currency")], accounts_cited=["A1"], direction=[("A1", "sent")],
               entity_assertions=[("A1", "pep")], screenings_clear=["sanctions"], kyc_refreshed="2026-01-01", says_certain=True)
    assert to_claims(from_claims(c)) == c


def test_triage_routes_scope_slips_to_review_and_drops_ill_typed():
    from nyaya_verify.narrative.claims import Claims, Ledger, Quantity, triage

    tx = [{"ts": "2026-01-01T00:00:00", "src_account": "A", "dst_account": "S", "amount": 100.0, "payment_format": "wire"},
          {"ts": "2026-01-02T00:00:00", "src_account": "S", "dst_account": "B", "amount": 90.0, "payment_format": "wire"}]
    led = Ledger(txns=tx, subject="S", kyc_as_of="2026-01-01", searches=[])
    slip = triage(Claims(quantities=[Quantity("count", 2, scope="in")]), led)   # 2 is the case total, not the inbound count
    assert slip["review"] and not slip["flag"]
    wrong = triage(Claims(quantities=[Quantity("count", 7, scope="in")]), led)
    assert wrong["flag"] and not wrong["review"]
    bad = triage(Claims(quantities=[Quantity("max", 0.998), Quantity("count", 27014.98)]), led)
    assert len(bad["dropped"]) == 2 and not bad["flag"]
