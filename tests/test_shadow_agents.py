"""A shadow pilot fed by an agent over MCP, the held list, and the case file of a case that did not come from the desk."""
import json
from pathlib import Path

import pytest

from nyaya_verify.cli import main
from nyaya_verify.mcp_server import build
from nyaya_verify.shadow import ShadowPilot

EX = Path(__file__).parents[1] / "examples" / "aml"


def load(name):
    d = json.loads((EX / name).read_text())
    if name == "argument_good.json":
        d["narrative"] = ""      # these tests are about what follows an accept; with text it would be held
    return d


def rpc(server, method, params=None):
    return server.handle({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})["result"]


def test_shadow_server_records_and_tells_nothing(tmp_path):
    ShadowPilot.start(tmp_path / "p", days=1)
    server = build(shadow=str(tmp_path / "p"), cases=str(EX / "case.json"), plugins=False)
    names = {t["name"] for t in rpc(server, "tools/list")["tools"]}
    assert "record_decision" in names and not names & {"verify_decision", "list_rules"}
    out = rpc(server, "tools/call", {"name": "record_decision",
                                     "arguments": {"case_id": "aml-h3", "argument": load("argument_bad.json")}})
    assert out["structuredContent"] == {"recorded": True}
    assert [(r["id"], r["outcome"], r["proposed"]) for r in ShadowPilot(tmp_path / "p").held()] == [("aml-h3", "held", "file_sar")]


def test_verification_tool_is_refused_in_shadow(tmp_path):
    ShadowPilot.start(tmp_path / "p", days=1)
    server = build(shadow=str(tmp_path / "p"), cases=str(EX / "case.json"), plugins=False)
    reply = server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "verify_decision", "arguments": {}}})
    assert "unknown tool" in reply["error"]["message"]


def test_environment_variable_and_a_missing_pilot(tmp_path, monkeypatch):
    monkeypatch.setenv("NYAYA_SHADOW", str(tmp_path / "none"))
    with pytest.raises(SystemExit, match="no shadow pilot"):
        build(plugins=False)


def test_report_writes_the_held_list(tmp_path, capsys):
    pilot = ShadowPilot.start(tmp_path / "p", days=1)
    pilot.observe(load("case.json"), load("argument_bad.json"), "json")
    main(["shadow", "report", str(tmp_path / "p"), "--held", str(tmp_path / "held.jsonl")])
    assert json.loads((tmp_path / "held.jsonl").read_text())["id"] == "aml-h3"


@pytest.mark.parametrize("name", ["case.json", "record.json"])
def test_case_file_from_your_own_case(name):
    casefile = pytest.importorskip("nyaya_verify.desk.casefile")
    cf = casefile.from_file(load(name))
    assert cf["counts"]["differs"] == 0 and cf["counts"]["recomputed"] == 5
    assert "Case file: aml-h3" in casefile.render(cf)


def test_case_file_is_aml_only():
    casefile = pytest.importorskip("nyaya_verify.desk.casefile")
    with pytest.raises(ValueError, match="AML"):
        casefile.from_file({"domain": "fraud"})


def outcomes(tmp_path):
    return [(r["id"], r["outcome"], r["faults"]) for r in ShadowPilot(tmp_path / "p").rows()[0]]


def test_a_run_that_recorded_nothing_is_held(tmp_path):
    pilot = ShadowPilot.start(tmp_path / "p", days=1)
    pilot.finished(load("case.json"))
    assert outcomes(tmp_path) == [("aml-h3", "held", ["no_decision_recorded"])]
    assert pilot.report()["domains"]["aml"]["workload"]["to_investigate"]["cases"] == 1


def test_a_recorded_run_is_left_as_it_is_and_a_later_silent_run_is_not(tmp_path):
    pilot = ShadowPilot.start(tmp_path / "p", days=1)
    pilot.observe(load("case.json"), load("argument_good.json"), "json")
    pilot.finished(load("case.json"))
    assert outcomes(tmp_path) == [("aml-h3", "accepted", [])]
    pilot.finished(load("case.json"))           # a second run of the same case that recorded nothing
    assert outcomes(tmp_path) == [("aml-h3", "held", ["no_decision_recorded"])]
    assert "finished" not in pilot.report()["left_out"]


def test_a_decision_on_an_altered_case_is_held(tmp_path):
    pilot = ShadowPilot.start(tmp_path / "p", days=1)
    altered = load("case.json")
    altered["evidence"] = altered["evidence"][1:]
    pilot.observe(altered, load("argument_good.json"), "json")
    pilot.finished(load("case.json"))
    assert outcomes(tmp_path) == [("aml-h3", "held", ["case_differs"])]


def test_record_decision_without_an_argument_is_an_error(tmp_path):
    ShadowPilot.start(tmp_path / "p", days=1)
    server = build(shadow=str(tmp_path / "p"), cases=str(EX / "case.json"), plugins=False)
    out = rpc(server, "tools/call", {"name": "record_decision", "arguments": {"case_id": "aml-h3"}})
    assert out["isError"] and ShadowPilot(tmp_path / "p").rows()[0] == []


def test_a_wrapped_agent_that_raises_still_counts(tmp_path):
    from nyaya_verify.shadow_hooks import watch

    def boom(case):
        raise RuntimeError("model down")
    with pytest.raises(RuntimeError):
        watch(ShadowPilot.start(tmp_path / "p", days=1), boom)(load("case.json"))
    assert outcomes(tmp_path) == [("aml-h3", "held", ["no_decision_recorded"])]


def test_finished_over_the_command_line_and_http(tmp_path):
    import threading

    from nyaya_verify.client import NyayaClient
    from nyaya_verify.sdk import Nyaya
    from nyaya_verify.server import make_app
    pilot = ShadowPilot.start(tmp_path / "p", days=1)
    main(["shadow", "finished", str(tmp_path / "p"), str(EX / "case.json")])
    assert outcomes(tmp_path) == [("aml-h3", "held", ["no_decision_recorded"])]
    srv = make_app(Nyaya(), port=0, api_key="k", shadow=pilot)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        client = NyayaClient(f"http://127.0.0.1:{srv.server_address[1]}", api_key="k")
        assert client.shadow_finished({**load("case.json"), "id": "other"})
    finally:
        srv.shutdown()
        srv.server_close()
    assert ("other", "held", ["no_decision_recorded"]) in outcomes(tmp_path)


@pytest.mark.parametrize("how", ["flag", "environment"])
def test_shadow_refuses_a_gate_and_says_it_is_on(tmp_path, monkeypatch, capsys, how):
    ShadowPilot.start(tmp_path / "p", days=1)
    monkeypatch.setenv("NYAYA_SHADOW_CASES", str(EX / "case.json"))
    kw = {"shadow": str(tmp_path / "p")} if how == "flag" else {}
    if how == "environment":
        monkeypatch.setenv("NYAYA_SHADOW", str(tmp_path / "p"))
    with pytest.raises(SystemExit, match="--gate cannot be used in shadow mode"):
        build(gate=True, plugins=False, **kw)
    build(plugins=False, **kw)
    assert f"SHADOW MODE (set by {'--shadow' if how == 'flag' else 'NYAYA_SHADOW'}" in capsys.readouterr().err


def test_a_transaction_without_a_field_is_named():
    casefile = pytest.importorskip("nyaya_verify.desk.casefile")
    record = load("record.json")
    del record["entities"][0]["attributes"]["transactions"][1]["counterparty"]
    with pytest.raises(ValueError, match="transaction 2 of entity A has no counterparty"):
        casefile.from_file(record)


@pytest.mark.parametrize("reply", [None, "", {}])
def test_a_wrapped_agent_with_no_reply_is_held_not_decided_by_the_rules(tmp_path, reply):
    from nyaya_verify.shadow_hooks import watch
    assert watch(ShadowPilot.start(tmp_path / "p", days=1), lambda case: reply)(load("case.json")) == reply
    assert outcomes(tmp_path) == [("aml-h3", "held", ["no_decision_recorded"])]


def test_erasing_by_subject_finds_a_case_the_agent_copied_without_the_reference(tmp_path):
    pilot = ShadowPilot.start(tmp_path / "p", days=1)
    mine = load("case.json")
    mine["meta"]["subject_ref"] = "cust-7"
    pilot.observe(load("case.json"), load("argument_good.json"), "json")
    pilot.finished(mine)
    assert outcomes(tmp_path) == [("aml-h3", "accepted", [])] and pilot.without_subject() == []
    assert pilot.erase(subject="cust-7") > 0 and pilot.rows()[0] == []


def call(server, arguments):
    return rpc(server, "tools/call", {"name": "record_decision", "arguments": arguments})


def shadow_server(tmp_path, cases):
    ShadowPilot.start(tmp_path / "p", days=1)
    return build(shadow=str(tmp_path / "p"), cases=str(cases), plugins=False)


def test_the_case_comes_from_the_host_not_from_the_agent(tmp_path):
    altered = {**load("case.json"), "entities": []}
    out = call(shadow_server(tmp_path, EX / "case.json"),
               {"case_id": "aml-h3", "case": altered, "argument": load("argument_bad.json")})
    assert out["structuredContent"] == {"recorded": True}
    pilot = ShadowPilot(tmp_path / "p")
    pilot.finished(load("case.json"))
    assert "case_differs" not in pilot.rows()[0][0]["faults"]


def test_shadow_needs_the_cases(tmp_path, monkeypatch):
    monkeypatch.delenv("NYAYA_SHADOW_CASES", raising=False)
    ShadowPilot.start(tmp_path / "p", days=1)
    with pytest.raises(SystemExit, match="needs your cases"):
        build(shadow=str(tmp_path / "p"), plugins=False)


@pytest.mark.parametrize("source", ["jsonl", "folder"])
def test_cases_from_a_lines_file_or_a_folder(tmp_path, source):
    case = load("case.json")
    if source == "jsonl":
        where = tmp_path / "cases.jsonl"
        where.write_text(json.dumps({**case, "id": "x"}) + "\n" + json.dumps(case) + "\n")
    else:
        where = tmp_path / "cases"
        where.mkdir()
        (where / "any name.json").write_text(json.dumps(case))
    server = shadow_server(tmp_path, where)
    assert call(server, {"case_id": "aml-h3", "argument": load("argument_bad.json")})["structuredContent"] == {"recorded": True}
    out = call(server, {"case_id": "../p/pilot", "argument": load("argument_bad.json")})
    assert out["isError"] and "no case with the id" in out["content"][0]["text"]


def test_an_argument_of_the_wrong_shape_is_refused_counted_and_can_be_sent_again(tmp_path):
    server = shadow_server(tmp_path, EX / "case.json")
    out = call(server, {"case_id": "aml-h3", "argument": {"claim_graph": {}}})
    said = out["content"][0]["text"]
    assert out["isError"] and "pratijna: Field required" in said and "accept" not in said
    assert [r["faults"] for r in ShadowPilot(tmp_path / "p").held()] == [["unextractable_claim"]]
    assert call(server, {"case_id": "aml-h3", "argument": load("argument_bad.json")})["structuredContent"] == {"recorded": True}
    pilot = ShadowPilot(tmp_path / "p")
    pilot.finished(load("case.json"))
    assert "unextractable_claim" not in pilot.rows()[0][0]["faults"]


@pytest.mark.parametrize("why", ["unwritable", "period over"])
def test_recorded_is_only_said_when_the_pilot_has_it(tmp_path, monkeypatch, why):
    server = shadow_server(tmp_path, EX / "case.json")
    if why == "unwritable":
        monkeypatch.setattr(server.shadow, "_write", lambda row: (_ for _ in ()).throw(OSError("disk full")))
    else:
        server.shadow.ends = server.shadow.began
    out = call(server, {"case_id": "aml-h3", "argument": load("argument_bad.json")})
    assert out["isError"] and "nothing was recorded" in out["content"][0]["text"]


def test_the_argument_shape_is_in_the_one_tool_offered(tmp_path):
    jsonschema = pytest.importorskip("jsonschema")
    server = shadow_server(tmp_path, EX / "case.json")
    tools = rpc(server, "tools/list")["tools"]
    assert [t["name"] for t in tools] == ["record_decision"]
    schema = tools[0]["inputSchema"]
    jsonschema.validate({"case_id": "aml-h3", "argument": load("argument_good.json")}, schema)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({"case_id": "aml-h3", "argument": {"claim_graph": {}}}, schema)
    assert "claims" not in schema["properties"]["argument"]["properties"]        # no ledger is read here
    assert len(json.dumps(tools)) < 4000


def test_a_refused_lookup_is_seen_in_the_report_until_answered(tmp_path):
    where = tmp_path / "cases"
    where.mkdir()
    (where / "a.jsonl").write_text("not json\n" + json.dumps(load("case.json")) + "\n")
    server = shadow_server(tmp_path, where)
    assert call(server, {"case_id": "nope", "argument": load("argument_bad.json")})["isError"]
    assert sum(ShadowPilot(tmp_path / "p").unreadable().values()) == 1
    assert call(server, {"case_id": "aml-h3", "argument": load("argument_bad.json")})["structuredContent"] == {"recorded": True}
    assert call(server, {"case_id": "nope", "argument": load("argument_bad.json")})["isError"]
    assert sum(ShadowPilot(tmp_path / "p").unreadable().values()) == 1
