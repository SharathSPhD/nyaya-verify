"""The loop around the verifier (docs/INTEGRATE.md, "Rules for your agent loop"): an accepted answer is final, every
revision is verified from scratch, and running out of tries goes to a person. The agents here are fixed scripts."""
import copy
import importlib.util
import json
from pathlib import Path

import pytest

from nyaya_verify.core.model import Case
from nyaya_verify.gate import ActionGate, ActionRefused
from nyaya_verify.sdk import Nyaya

EX = Path(__file__).parents[1] / "examples"
load = lambda name: json.loads((EX / "aml" / name).read_text())  # noqa: E731
CASE, GOOD, BAD = load("case.json"), load("argument_good.json"), load("argument_bad.json")
GOOD = {**GOOD, "narrative": ""}      # these tests are about what follows an accept; with text it would not be one


def scripted(*replies):
    """decide/revise that give `replies` in turn (the last one repeats) and count the calls."""
    calls = []

    def next_reply(*_):
        calls.append(1)
        return copy.deepcopy(replies[min(len(calls), len(replies)) - 1])
    return next_reply, calls


def test_the_fixtures_are_what_the_tests_assume():
    assert Nyaya().verify("aml", CASE, GOOD).verdict == "accept"
    assert Nyaya().verify("aml", CASE, BAD).verdict == "repair"


def test_an_accepted_answer_is_not_sent_back():
    decide, _ = scripted(GOOD)
    revise, revised = scripted(BAD)
    attempts = Nyaya().run("aml", CASE, decide, revise)
    assert [v.verdict for v in attempts] == ["accept"] and not revised
    attempts = Nyaya().run("aml", CASE, scripted(BAD)[0], scripted(GOOD, BAD)[0])
    assert [v.verdict for v in attempts] == ["repair", "accept"]         # stops at the first accept


def test_every_revision_is_verified_from_scratch():
    worse = copy.deepcopy(GOOD)
    worse["hetu"][0]["value"] = not worse["hetu"][0]["value"]            # "fixes" the fault and breaks a fact
    attempts = Nyaya().run("aml", CASE, scripted(BAD)[0], scripted(worse)[0], max_repairs=1)
    assert attempts[-1].verdict != "accept"
    again = Nyaya().run("aml", CASE, scripted(BAD)[0], scripted(BAD)[0], max_repairs=1)
    assert [v.verdict for v in again] == ["repair", "repair"]


def test_out_of_tries_goes_to_a_person():
    sent = []
    decide, calls = scripted(BAD)
    guarded = Nyaya().guard("aml", max_repairs=2, on_escalate=lambda case, attempts: sent.append(attempts))(decide)
    _, final = guarded(Case.model_validate(CASE))
    assert not final.accepted and len(calls) == 3 and len(sent) == 1 and len(sent[0]) == 3
    with pytest.raises(ActionRefused):
        Nyaya().guard("aml", block=True)(scripted(BAD)[0])(
            Case.model_validate(CASE))


def test_an_accept_ticket_does_not_cover_a_later_unverified_answer():
    n = Nyaya()
    case = Case.model_validate(CASE)
    gate = ActionGate("test-key-0123456789-0123456789-abcdef")
    ticket = gate.issue(n.verify("aml", case, GOOD), case, params={"args": [], "kwargs": {}}, requested_by="agent:x")
    act = gate.guard(lambda case_id, decision: "done")
    with pytest.raises(ActionRefused):
        act(case.id, "close_no_action", ticket=ticket)


def test_langgraph_node_counts_tries_and_an_unreadable_reply_goes_to_a_person():
    verification_node = pytest.importorskip("nyaya_verify.integrations.langgraph").verification_node  # private tree
    node = verification_node(Nyaya(), "aml", max_repairs=2)
    state = {"case": CASE, "argument": BAD}
    seen = []
    for _ in range(3):
        state.update(node(state))
        seen.append(state["verdict"])
    assert seen == ["repair", "repair", "escalate"]
    assert node({"case": CASE, "argument": "I changed my mind"})["verdict"] == "escalate"


def test_the_connect_agent_example_stops_at_accept_and_gives_up_to_a_person(monkeypatch, capsys):
    spec = importlib.util.spec_from_file_location("connect_agent", EX / "connect_agent.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)

    def reply(argument):
        return {"choices": [{"message": {"tool_calls": [{"id": "c1", "type": "function", "function": {
            "name": "submit_argument", "arguments": json.dumps(argument)}}]}}]}
    for argument, code, asked in ((GOOD, 0, 1), (BAD, 1, 3)):
        calls = []
        monkeypatch.setattr(m, "ask", lambda *a, _r=argument, _c=calls: _c.append(1) or reply(_r))
        monkeypatch.setattr(m, "build_cases", lambda *a: [(Case.model_validate(CASE), [])])
        assert m.main(["aml", "--url", "http://unused", "--model", "m"]) == code and len(calls) == asked
    assert "send to a person" in capsys.readouterr().out
