"""An agent that answers without a readable argument must reach a person, not crash the loop or slip through."""
import json
from pathlib import Path

import pytest

from nyaya_verify.gate import ActionRefused
from nyaya_verify.audit import AuditLog
from nyaya_verify.core.model import Case
from nyaya_verify.sdk import Nyaya

CASE = Case.model_validate(json.loads((Path(__file__).parents[1] / "examples/aml/case.json").read_text()))
CHATTER = {"choices": [{"finish_reason": "length", "message": {"content": "I think this is suspicious"}}]}
BROKEN = {"choices": [{"message": {"tool_calls": [{"function": {"name": "submit_argument", "arguments": "{\"case_id\": "}}]}}]}


@pytest.mark.parametrize("reply", [CHATTER, BROKEN, {"choices": []}, None, "free text"])
def test_the_loop_escalates_and_records_it(tmp_path, reply):
    log = AuditLog(tmp_path / "audit.jsonl")
    attempts = Nyaya(audit=log).run("aml", CASE, lambda c: reply, adapter="openai-tools")
    assert [v.verdict for v in attempts] == ["escalate"] and not attempts[0].accepted
    assert (tmp_path / "audit.jsonl").read_text().count("\n") == 1 and log.verify_chain().ok


def test_guard_sends_it_to_the_human_queue_and_block_refuses():
    queued = []
    nyaya = Nyaya()
    decide = nyaya.guard("aml", adapter="openai-tools", on_escalate=lambda c, a: queued.append(c.id))(lambda c: CHATTER)
    _, v = decide(CASE)
    assert v.verdict == "escalate" and queued == [CASE.id]
    with pytest.raises(ActionRefused):
        nyaya.guard("aml", adapter="openai-tools", block=True)(lambda c: CHATTER)(CASE)


def test_verify_still_raises_and_so_does_a_wrong_adapter_name():
    with pytest.raises(ValueError, match="no submit_argument"):
        Nyaya().verify("aml", CASE, CHATTER, adapter="openai-tools")
    with pytest.raises((KeyError, ValueError)):
        Nyaya().run("aml", CASE, lambda c: CHATTER, adapter="no-such-adapter")
