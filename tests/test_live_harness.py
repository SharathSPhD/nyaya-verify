"""Plumbing test for the live-LLM harness using a FAKE model. This is not evidence of live behaviour;
live results come from `examples/agents/live_run.py` with `claude -p` and are reported separately."""
import json
import sys
from pathlib import Path

import pytest

AG = Path(__file__).parents[1] / "examples" / "agents"
sys.path.insert(0, str(AG))


def fake_llm_factory():
    from common import load
    case, bad, good = load("aml")
    state = {"i": 0}

    def llm(prompt):
        state["i"] += 1
        if "[verifier]" not in prompt:
            return "```json\n" + json.dumps({"action": "verify", "argument": bad}) + "\n```"
        if '"verdict": "repair"' in prompt.split("[verifier]")[-1][:80]:
            return json.dumps({"action": "verify", "argument": good})
        return json.dumps({"action": "final", "decision": "file_sar", "text": "ok"})
    return llm


def test_extract_json_handles_fences_and_noise():
    from live_llm import _extract_json
    assert _extract_json('noise ```json\n{"a": 1}\n``` tail') == {"a": 1}
    assert _extract_json('here: {"a": {"b": 2}} done') == {"a": {"b": 2}}


def test_langgraph_live_harness_with_fake_llm():
    pytest.importorskip("langgraph")
    import live_run
    out = live_run.main(["--framework", "langgraph", "--cases", "1"], llm=fake_llm_factory())
    s = out[0]
    assert s["llm"].startswith("FAKE") and s["called_verifier"] and s["verdicts"] == ["repair", "accept"]
    assert s["resubmitted_after_repair"] and not s["acted_without_accept"]


def test_bypass_is_recorded():
    pytest.importorskip("langgraph")
    import live_run
    out = live_run.main(["--framework", "langgraph", "--cases", "1"],
                        llm=lambda p: json.dumps({"action": "final", "decision": "file_sar", "text": "x"}))
    assert not out[0]["called_verifier"] and out[0]["acted_without_accept"]
