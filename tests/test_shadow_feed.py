"""Getting a live feed into the shadow pilot: the REST route, the client and the agent wrapper."""
import json
import threading
import time
from pathlib import Path

import pytest

from nyaya_verify.client import NyayaClient
from nyaya_verify.sdk import Nyaya
from nyaya_verify.server import make_app
from nyaya_verify.shadow import ShadowPilot
from nyaya_verify.shadow_hooks import watch

EXAMPLES = Path(__file__).resolve().parents[1] / "examples/aml"
CASE, GOOD = (json.loads((EXAMPLES / f"{n}.json").read_text()) for n in ("case", "argument_good"))


def case(i):
    return {**CASE, "id": i}


def said(i):
    return {"kind": "json", "payload": {**GOOD, "case_id": i}}


@pytest.fixture
def served(tmp_path):
    pilot = ShadowPilot.start(tmp_path / "p")
    srv = make_app(Nyaya(), port=0, api_key="k", shadow=pilot)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield pilot, f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def test_the_feed_is_taken_and_no_verdict_comes_back(served):
    pilot, url = served
    client = NyayaClient(url, api_key="k")
    assert client.shadow_observe(case("A1"), said("A1")) is True
    assert client.shadow_decided("A1", "close_alert") is True
    reply = client._req("POST", "/v1/shadow/observe", {"case": case("A2")})
    assert set(reply) == {"request_id"}                      # nothing a flow could branch on
    rows, _ = pilot.rows()
    assert {r["id"] for r in rows} == {"A1", "A2"}
    assert next(r for r in rows if r["id"] == "A1")["decision"] == "close_alert"


def test_a_feed_without_the_key_or_without_a_pilot_is_refused(served):
    pilot, url = served
    assert NyayaClient(url, api_key="wrong").shadow_observe(case("A1")) is False
    assert pilot.rows()[0] == []
    srv = make_app(Nyaya(), port=0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        assert NyayaClient(f"http://127.0.0.1:{srv.server_address[1]}").shadow_observe(case("A1")) is False
    finally:
        srv.shutdown()


def test_an_unreachable_server_does_not_raise():
    assert NyayaClient("http://127.0.0.1:9", api_key="k").shadow_observe(case("A1")) is False


def test_a_watched_agent_behaves_as_before(tmp_path):
    pilot = ShadowPilot.start(tmp_path / "p")

    def agent(item):
        if item["id"] == "boom":
            raise LookupError("the agent's own failure")
        return said(item["id"])

    watched = watch(pilot, agent)
    assert watched(case("A1")) == said("A1")
    with pytest.raises(LookupError):
        watched(case("boom"))
    assert watch(pilot, agent, case_of=lambda item: item["missing"])(case("A2")) == said("A2")
    # the run that raised recorded nothing and is still a case a person has to take up
    assert [(r["id"], r["faults"]) for r in pilot.rows()[0]][1] == ("boom", ["no_decision_recorded"])
    assert [r["id"] for r in pilot.rows()[0]] == ["A1", "boom"] and sum(pilot.unreadable().values()) == 1


def test_a_score_reaches_the_pilot_over_http_and_from_a_watched_agent(served, tmp_path):
    fed, url = served
    pilot = ShadowPilot.start(tmp_path / "watched")
    watch(pilot, lambda item: said("A2"), score_of=lambda item: 0.25)(case("A2"))
    watch(pilot, lambda item: said("A3"), score_of=lambda item: item["missing"])(case("A3"))   # no score, not lost
    rows = [json.loads(line) for line in pilot.log.read_text().splitlines()]
    assert [r.get("score") for r in rows] == [0.25, None]
    assert NyayaClient(url, api_key="k").shadow_observe(case("A4"), said("A4"), score=0.75) is True
    assert json.loads(fed.log.read_text().splitlines()[-1])["score"] == 0.75


def test_the_feed_works_with_role_tokens(tmp_path):
    pytest.importorskip("jwt")
    from nyaya_verify.api_auth import ApiAuthenticator, api_token
    from nyaya_verify.approvers import generate_keypair
    private, public = generate_keypair()
    (tmp_path / "k.pub").write_bytes(public)
    auth = ApiAuthenticator(local={"public_keys": [{"key": str(tmp_path / "k.pub"), "subject": "svc", "roles": ["submit"]}]})
    pilot = ShadowPilot.start(tmp_path / "p")
    srv = make_app(Nyaya(), port=0, api_auth=auth, shadow=pilot)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        client = NyayaClient(url, token=lambda: api_token(private, "svc", ["submit"]))
        assert client.shadow_observe(case("A1"), said("A1")) is True and client.not_taken == 0
        keyed = NyayaClient(url, api_key="k")
        assert keyed.shadow_observe(case("A2")) is False and keyed.not_taken == 1
        assert [r["id"] for r in pilot.rows()[0]] == ["A1"] and not pilot.unreadable()    # an outsider adds no line
    finally:
        srv.shutdown()
        srv.server_close()


@pytest.mark.parametrize("body,limit", [({"case": None}, 2_000_000), ({}, 2_000_000), ({"case": {"x": "y" * 500}}, 100)])
def test_a_case_the_server_turns_away_is_still_counted(tmp_path, body, limit):
    pilot = ShadowPilot.start(tmp_path / "p")
    srv = make_app(Nyaya(), port=0, api_key="k", shadow=pilot, max_body=limit)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        client = NyayaClient(f"http://127.0.0.1:{srv.server_address[1]}", api_key="k")
        client._feed("/v1/shadow/observe", body)
        for _ in range(100):                                 # an oversized body is answered before the line is written
            if pilot.unreadable():
                break
            time.sleep(0.02)
        assert sum(pilot.unreadable().values()) == 1
        client._feed("/v1/shadow/decided", {})                       # a bad decision is not a case
        assert sum(pilot.unreadable().values()) == 1
    finally:
        srv.shutdown()
        srv.server_close()
