"""What an erasure must reach: references that are numbers, and free text in any field of a record."""
import json
from datetime import date
from pathlib import Path

import pytest

from nyaya_verify.audit import AuditLog
from nyaya_verify.retention import Vault
from nyaya_verify.sdk import Nyaya

pytest.importorskip("cryptography")
EXAMPLES = Path(__file__).resolve().parents[1] / "examples/aml"
CASE, GOOD = (json.loads((EXAMPLES / f"{n}.json").read_text()) for n in ("case", "argument_good"))
TOLD = "John Smith of 4 High Street"


def record(tmp_path, ref, argument=GOOD):
    log = AuditLog(tmp_path / "audit.jsonl", vault=Vault(tmp_path / "vault"))
    case = {**CASE, "meta": {**CASE["meta"], "subject_ref": ref}}
    Nyaya(audit=log).verify("aml", case, {"kind": "json", "payload": argument}, "json")
    return log


@pytest.mark.parametrize("ref", [7741, 0, "CUST-1"])
def test_a_reference_that_is_a_number_can_be_ended(tmp_path, ref):
    log = record(tmp_path, ref)
    log.vault.end(date(2000, 1, 1), "relationship_end", "xx", subject=str(ref))
    assert log.vault.purge({"xx": {"years": 1, "basis": "test"}}, apply=True, today=date(2100, 1, 1))
    assert all(r.get("erased") for r in log.read())


def test_an_end_for_an_unknown_reference_fails_aloud(tmp_path):
    log = record(tmp_path, {"name": TOLD})                          # not a reference: not kept
    with pytest.raises(KeyError, match="nothing is recorded"):
        log.vault.end(date(2000, 1, 1), "relationship_end", "xx", subject=str({"name": TOLD}))
    assert "Smith" not in (tmp_path / "audit.jsonl").read_text()


def test_agent_words_and_notes_are_not_left_in_clear(tmp_path):
    argument = {**GOOD, "nigamana": {"decision": TOLD}, "udaharana": [{"rule_id": TOLD, "version": 1}]}
    log = record(tmp_path, "CUST-1", argument)
    log.append({"type": "analyst_decision", "case_id": CASE["id"], "note": TOLD, "outcome": "override"})
    assert "Smith" not in (tmp_path / "audit.jsonl").read_text()
    assert log.read()[0]["agent_decision"] == "other" and log.read()[1]["note"] == TOLD
    assert log.verify_chain().ok


def test_agent_words_are_not_in_clear_without_retention_either(tmp_path):
    log = AuditLog(tmp_path / "audit.jsonl")
    Nyaya(audit=log).verify("aml", CASE, {"kind": "json", "payload": {**GOOD, "nigamana": {"decision": TOLD}}}, "json")
    assert log.read()[0]["agent_decision"] == "other"
