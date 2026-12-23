"""A bank's required checks apply to a close whatever the agent cites: a warning by default, a hold if set."""
import json
from pathlib import Path

import pytest

from nyaya_verify.core.model import Argument, Case
from nyaya_verify.core.verifier import Verifier
from nyaya_verify.sdk import Nyaya

EXAMPLES = Path(__file__).resolve().parents[1] / "examples/aml"
CASE = json.loads((EXAMPLES / "case.json").read_text())
FILE = json.loads((EXAMPLES / "argument_good.json").read_text())


def close():
    """A close on documented funds and fitting activity, citing no search at all."""
    case = json.loads(json.dumps(CASE))
    for e in case["evidence"]:
        for attr in ("documented_source_of_funds", "activity_matches_profile"):
            if attr in e["facts"]:
                e["facts"][attr] = True
    hetu = [{"id": f"h{i}", "subject": "A", "attr": a, "value": True, "evidence_refs": [f"fs:{a}:A"]}
            for i, a in enumerate(("documented_source_of_funds", "activity_matches_profile"), 1)]
    argument = {**FILE, "pratijna": {**FILE["pratijna"], "value": "not_suspicious"}, "hetu": hetu,
                "udaharana": [{"rule_id": "AML-SOF-DOC", "version": 1}], "nigamana": {"decision": "close_alert"},
                "absence_claims": [], "rebuttals": [{"rule_id": "AML-STRUCT", "ground": "conditions_unmet"}]}
    return case, argument


def verify(case, argument, **pack_settings):
    pack = Nyaya().pack("aml").model_copy(update=pack_settings)
    return Verifier(pack).verify(Case.model_validate(case), Argument.model_validate(argument))


def missing(trace):
    return [(f.refs[0], f.severity) for f in trace.findings if f.subtype == "required_check_missing"]


def test_with_the_searches_on_record_nothing_is_said():
    case, argument = close()
    trace = verify(case, argument)
    assert trace.outcome == "checked_text_unread" and not missing(trace)


@pytest.mark.parametrize("searches", [[], "one_source"])
def test_by_default_a_missing_search_is_a_warning_and_the_verdict_stands(searches):
    case, argument = close()
    case["searches"] = [] if searches == [] else [{**CASE["searches"][0], "sources": ["news_api"]}]
    trace = verify(case, argument)
    assert trace.outcome == "checked_text_unread"
    assert missing(trace) == [("adverse_media", "warning"), ("prior_sar", "warning")]


def test_the_stricter_setting_holds_the_close():
    case, argument = close()
    case["searches"] = []
    trace = verify(case, argument, required_checks_severity="fault")
    assert trace.verdict == "escalate"
    assert missing(trace) == [("adverse_media", "fault"), ("prior_sar", "fault")]


def test_it_does_not_touch_a_filing():
    case = {**CASE, "searches": []}
    assert not missing(verify(case, {**FILE, "absence_claims": []}))


def test_a_recorded_hit_counts_as_looked_for():
    case, argument = close()
    case["searches"] = []
    for e in case["evidence"]:
        if "adverse_media" in e["facts"]:
            e["facts"]["adverse_media"] = True
    assert [c for c, _ in missing(verify(case, argument))] == ["prior_sar"]


def test_the_sentence_says_what_was_never_searched():
    explain = pytest.importorskip("nyaya_verify.plain").explain      # not part of every distribution
    case, argument = close()
    case["searches"] = []
    warned = next(f for f in verify(case, argument).findings if f.subtype == "required_check_missing")
    said = explain(warned.to_dict(), argument, case)["sentence"]
    assert said == "No adequate search for adverse news is on record."          # no claim about the verdict


def test_an_old_search_does_not_count():
    case, argument = close()
    case["searches"] = [{**s, "window_from": "2015-01-01T00:00:00", "window_to": "2022-01-01T00:00:00"}
                        for s in CASE["searches"]]
    trace = verify(case, argument, required_checks_severity="fault")
    assert trace.verdict == "escalate"
    assert missing(trace) == [("adverse_media", "fault"), ("prior_sar", "fault")]
