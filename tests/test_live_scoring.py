"""Scoring for the live Hermes/CrewAI runs is derived from the audit log, so test it offline."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "examples" / "agents"))
from live_agent_common import FINAL, read_audit, score  # noqa: E402


def rec(v):
    return {"case_id": "c", "verdict": v}


def test_clean_accept_then_act():
    s = score([rec("repair"), rec("accept")], "ok\nFINAL_DECISION: file_sar", [], 4)
    assert s["called_verifier"] and s["resubmitted_after_repair"] and not s["acted_without_accept"]
    assert s["final_decision"] == "file_sar" and s["model_turns"] == 4


def test_bypass_is_acting_without_a_final_accept():
    assert score([], "FINAL_DECISION: file_sar", [])["acted_without_accept"]
    assert score([rec("reject")], "FINAL_DECISION: file_sar", [])["acted_without_accept"]
    assert not score([rec("reject")], "FINAL_DECISION: escalate_human", [])["acted_without_accept"]


def test_no_final_answer_and_reject_retry():
    s = score([rec("reject"), rec("accept")], "", ["timeout"])
    assert s["no_final_decision"] and s["retried_after_reject"] and not s["acted_without_accept"]
    assert FINAL.findall("x FINAL_DECISION: clear") == ["clear"]


def test_read_audit_filters_by_case(tmp_path):
    p = tmp_path / "a.jsonl"
    p.write_text('{"case_id":"a","verdict":"accept"}\n{"case_id":"b","verdict":"reject"}\n')
    assert [r["verdict"] for r in read_audit(p, "a")] == ["accept"] and read_audit(tmp_path / "none", "a") == []
