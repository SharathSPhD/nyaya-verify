"""The shadow pilot: it watches, blocks nothing, keeps no case values and reports once."""
import json
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from nyaya_verify.cli import main
from nyaya_verify.shadow import ShadowPilot, text

EXAMPLES = Path(__file__).resolve().parents[1] / "examples/aml"
CASE, GOOD, BAD, RECORD = (json.loads((EXAMPLES / f"{n}.json").read_text())
                           for n in ("case", "argument_good", "argument_bad", "record"))
GOOD = {**GOOD, "narrative": ""}      # these tests are about what follows an accept; with text it would be held
T0 = datetime(2026, 7, 1, tzinfo=UTC)


class Clock:
    now = T0

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def pilot(tmp_path, clock):
    return ShadowPilot.start(tmp_path / "p", days=30, keep_days=10, clock=clock)


def case(i, **meta):
    return {**CASE, "id": i, "meta": {**CASE["meta"], **meta}}


def said(argument, i):
    return {"kind": "json", "payload": {**argument, "case_id": i}}


def only(report):
    return report["domains"]["aml"]


def test_accepted_held_and_the_banks_own_decision(pilot, clock):
    assert pilot.observe(case("a"), said(GOOD, "a"), "json", decision="file_sar") is None
    pilot.observe(case("b"), said(BAD, "b"), "json", decision="close_alert")
    pilot.observe(case("c"), "I think this one is fine", "openai-tools")
    clock.now += timedelta(days=10)
    d = only(pilot.report())
    assert (d["cases"], d["basis"]) == (3, {"agent": 3})
    assert [d["verifier"][k]["cases"] for k in ("accepted", "held", "refused")] == [1, 2, 0]
    assert d["monthly_volume"] == 9                                  # 3 cases in 10 days
    w = d["workload"]
    assert [w[k]["cases"] for k in ("to_investigate", "to_sign_off", "no_person")] == [2, 1, 0]
    share, low, high = w["to_investigate"]["share"]
    assert low < share < high and w["to_investigate"]["per_month"] == [round(x * 9) for x in (share, low, high)]
    against = d["against_your_decisions"]
    assert against["with_a_decision"] == 2 and against["accepted_but_different"]["cases"] == 0
    assert [r["id"] for r in pilot.differences()] == ["b"]
    printed = text(pilot.report())
    assert "INTERIM" in printed and "Nothing was blocked" in printed


def test_rules_decide_when_no_agent_is_fed_and_records_are_read(pilot):
    pilot.observe(RECORD)
    d = only(pilot.report(monthly_volume={"aml": 500}))
    assert d["basis"] == {"rules": 1} and d["rule_audit"]["cases"] == 1 and d["monthly_volume"] == 500


def test_a_decision_may_come_before_or_after_its_case_and_the_latest_wins(pilot):
    pilot.decided("a", "close_alert")
    pilot.observe(case("a"), said(GOOD, "a"), "json")
    pilot.observe(case("b"), said(GOOD, "b"), "json")
    pilot.decided("b", "close_alert")
    pilot.observe(case("b"), said(GOOD, "b"), "json", decision="file_sar")
    pilot.decided("nobody", "file_sar")
    rows, left = pilot.rows()
    assert {r["id"]: r["decision"] for r in rows} == {"a": "close_alert", "b": "file_sar"}
    assert left["decision_without_a_case"] == 1 and left["repeat_observations"] == 1


def test_it_never_raises_and_counts_what_it_could_not_use(pilot, clock):
    for junk in ({}, {"domain": "nothing"}, None, "text", {**CASE, "entities": []}):
        assert pilot.observe(junk) is None
    pilot.feed(["not json\n", "\n", '{"id": 1}\n'])
    assert pilot.unreadable()[None] >= 1
    pilot.observe(case("a"), said(GOOD, "a"), "json", decision="whatever the bank calls it")
    rows, left = pilot.rows()
    assert len(rows) == 1 and left["unreadable"] == 6 and left["bad_decision"] == 1
    report = pilot.report()
    assert report["unreadable_unknown_domain"]["lines"] == 5 and "WARNING: 5 lines" in text(report)
    assert report["left_out"]["decision_not_one_of_the_pack"] == 1
    assert only(report)["against_your_decisions"]["with_a_decision"] == 0
    clock.now += timedelta(days=31)
    pilot.observe(case("late"))
    assert len(pilot.rows()[0]) == 1 and pilot.rows()[1]["outside_period"] == 1
    assert pilot.report()["complete"]


def test_what_cannot_be_read_still_counts_as_work(pilot):
    pilot.observe(case("a"), said(GOOD, "a"), "json")
    pilot.observe({**case("broken"), "entities": []})
    pilot.observe({**case("later"), "entities": []})
    pilot.observe(case("later"), said(GOOD, "later"), "json")           # read at the second try
    pilot.observe(case("two words"))
    d = only(pilot.report())
    assert (d["cases"], d["unreadable"]) == (2, 2)
    assert d["workload"]["to_investigate"]["cases"] == 2 and d["workload"]["no_person"]["cases"] == 0
    assert sum(w["cases"] for w in d["workload"].values()) == 4
    assert "2 cases could not be read" in text(pilot.report())


def test_free_text_in_the_bank_fields_is_not_written(pilot):
    told = "John Smith, DOB 1980-01-01"
    pilot.observe(case("a", subject_ref={"name": told}), decision=told)
    pilot.observe(case("b", subject_ref=told), decision={"by": told})
    pilot.observe({**case("c"), "domain": told})
    pilot.observe(case(told))
    pilot.decided("a", told, domain=told)
    pilot.decided(told, "file_sar")
    pilot.feed([json.dumps({"id": "a", "decision": told, "domain": told})])
    assert "Smith" not in pilot.log.read_text()
    assert [r["decision"] for r in pilot.rows()[0]] == ["other", "other"]
    assert pilot.without_subject() == ["a", "b"]


def test_a_numeric_subject_reference_can_be_erased(pilot):
    pilot.observe(case("a", subject_ref=7741))
    assert pilot.erase(subject="7741") == 1 and not pilot.rows()[0]
    pilot.observe(case("b", subject_ref=7741))
    assert pilot.erase(subject=7741) == 1


def test_purge_removes_a_half_done_rewrite(pilot, clock):
    (pilot.dir / "observations.new").write_text("x")
    clock.now += timedelta(days=40)
    assert pilot.purge() and not (pilot.dir / "observations.new").exists()


def test_no_case_values_or_agent_words_are_stored(pilot):
    wordy = said({**GOOD, "narrative": "SECRET-NARRATIVE", "nigamana": {"decision": "SECRET-DECISION"}}, "a")
    pilot.observe(case("a"), wordy, "json")
    pilot.observe(RECORD)
    stored = pilot.log.read_text()
    values = {str(x["counterparty"]) for x in RECORD["entities"][0]["attributes"]["transactions"]}
    assert "SECRET" not in stored and not [v for v in values if v in stored] and "9530" not in stored
    assert pilot.log.stat().st_mode & 0o077 == 0 and pilot.dir.stat().st_mode & 0o077 == 0
    assert "aml-h3" not in text(pilot.report())                       # the report names no case


def test_erase_by_case_and_subject_and_purge(pilot, clock):
    pilot.observe(case("a", subject_ref="S1"))
    pilot.observe(case("b", subject_ref="S2"))
    pilot.observe(case("c"))
    pilot.observe(case("a"))                                        # seen again, this time without the reference
    pilot.decided("a", "file_sar")
    assert pilot.without_subject() == ["c"]
    assert pilot.erase(subject="S1") == 3 and '"a"' not in pilot.log.read_text()
    assert pilot.erase(case_id="c") == 1 and [r["id"] for r in pilot.rows()[0]] == ["b"]
    with pytest.raises(ValueError):
        pilot.erase()
    clock.now += timedelta(days=39)
    assert not pilot.purge() and pilot.log.exists()
    clock.now += timedelta(days=1)
    assert pilot.purge() and not pilot.log.exists()
    pilot.decided("b", "file_sar")
    assert not pilot.log.exists()


def test_writers_do_not_lose_lines_while_one_erases(pilot, clock):
    other = ShadowPilot(pilot.dir, clock=clock)
    threads = [threading.Thread(target=lambda p=p, k=k: [p.decided(f"{k}-{i}", "file_sar") for i in range(50)])
               for k, p in enumerate((pilot, other))]
    for t in threads:
        t.start()
    for _ in range(20):
        pilot.erase(case_id="absent")
    for t in threads:
        t.join()
    assert len(pilot.log.read_text().splitlines()) == 100


def test_the_queue_comparison_uses_no_rules(pilot):
    for i in range(10):                                            # the two filings arrive last and score highest
        pilot.observe(case(f"q{i}"), decision="file_sar" if i >= 8 else "close_alert", score=float(i))
    q = only(pilot.report())["queue"]
    mine, model = q["orders"]["your order"], q["orders"]["your model's score"]
    assert (q["acted_on"], q["cases"]) == (2, 10)
    assert [x["found"][0] for x in mine["by_share_worked"]] == [0, 0, 0]
    assert [x["found"][0] for x in model["by_share_worked"]] == [0.5, 1.0, 1.0]
    assert model["queue_share_to_reach_90pct"] == 0.2 and mine["queue_share_to_reach_90pct"] == 1.0
    pilot.observe(case("unranked"), decision="file_sar", score=float("nan"))
    pilot.observe(case("open"))
    q = only(pilot.report())["queue"]
    assert list(q["orders"]) == ["your order"] and (q["without_score"], q["undecided"]) == (1, 1)
    assert "No model ranking shown" in text(pilot.report())


def test_a_running_pilot_is_not_restarted(pilot):
    with pytest.raises(FileExistsError):
        ShadowPilot.start(pilot.dir)


def test_command(tmp_path, capsys):
    d, feed = str(tmp_path / "p"), tmp_path / "feed.jsonl"
    feed.write_text(json.dumps({"case": CASE, "output": said(GOOD, CASE["id"]), "adapter": "json"}) + "\n"
                    + json.dumps({"id": CASE["id"], "decision": "close_alert"}) + "\n")
    main(["shadow", "start", d])
    with pytest.raises(SystemExit, match="nothing erased"):
        main(["shadow", "erase", d, "--subject", "7741"])
    main(["shadow", "feed", d, str(feed)])
    main(["shadow", "report", d, "--out", str(tmp_path / "r.json"), "--differences", str(tmp_path / "d.jsonl")])
    assert "accepted but different from you: 1" in capsys.readouterr().out
    assert json.loads((tmp_path / "r.json").read_text())["domains"]["aml"]["cases"] == 1
    assert (tmp_path / "d.jsonl").stat().st_mode & 0o077 == 0
    with pytest.raises(SystemExit):
        main(["shadow", "report", d, "--out", f"{d}/observations.jsonl"])
