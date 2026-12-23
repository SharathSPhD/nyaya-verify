"""A record becomes a case the verifier can check (docs/INTEGRATE.md). Missing inputs are reported, never read as False."""
import json
from datetime import datetime
from pathlib import Path

import pytest

from nyaya_verify.builtin import builtin_features
from nyaya_verify.intake import build_case, build_cases, contract
from nyaya_verify.sdk import Nyaya

EXAMPLES = Path(__file__).parents[1] / "examples"
STORE = builtin_features()


def load(domain, name):
    return json.loads((EXAMPLES / domain / f"{name}.json").read_text())


@pytest.mark.parametrize("domain", ["screening", "aml", "fraud"])
def test_the_example_record_gives_the_example_case(domain):
    case, _ = build_case(load(domain, "record"), STORE)
    assert {e.id: e.facts for e in case.evidence} == {e["id"]: e["facts"] for e in load(domain, "case")["evidence"]}
    v = Nyaya().verify(domain, case.model_dump(mode="json"), load(domain, "argument_good"))
    assert v.outcome == "checked_text_unread", v.feedback()


def test_missing_inputs_are_left_out_and_said():
    record = load("aml", "record")
    attrs = record["entities"][0]["attributes"]
    del attrs["media_hits"], attrs["prior_sars"]
    case, skipped = build_case(record, STORE)
    facts = {name for e in case.evidence for name in e.facts}
    assert not facts & {"adverse_media", "prior_sar"}, "not looked up is not the same as nothing found"
    assert any(s.startswith("adverse_media:") and "media_hits" in s for s in skipped)


def test_one_case_per_list_entry():
    record = load("screening", "record")
    record["entities"].append({"id": "L2", "kind": "list_entry",
                               "attributes": {"name": "Zed Quux", "dob": "1950-01-01", "nationality": "FR"}})
    with pytest.raises(ValueError, match="build_cases"):
        build_case(record, STORE)
    built = build_cases(record, STORE)
    assert [c.id for c, _ in built] == ["screening-h3:L", "screening-h3:L2"]
    argument = {**load("screening", "argument_good"), "case_id": "screening-h3:L"}
    v = Nyaya().verify("screening", built[0][0].model_dump(mode="json"), argument)
    assert v.outcome == "checked_text_unread", v.feedback()      # the unrelated second entry no longer blocks the true one
    assert not Nyaya().verify("screening", built[1][0].model_dump(mode="json"),
                              {**argument, "case_id": "screening-h3:L2"}).accepted


@pytest.mark.parametrize("domain", ["screening", "aml", "fraud"])
def test_contract_has_what_the_agent_needs(domain):
    given = contract(Nyaya().pack(domain), datetime(2026, 6, 1))
    assert given["decisions"] and given["escalate_decision"] and given["absence_requirements"] is not None
    assert all(r["id"] and r["version"] and r["when"]["all"] and r["conclusion"]["value"] for r in given["rules"])


def test_null_is_missing_not_false():
    """Issue 650."""
    record = load("aml", "record")
    attrs = record["entities"][0]["attributes"]
    attrs["media_hits"] = attrs["sof_documented"] = None
    case, skipped = build_case(record, STORE)
    facts = {name for e in case.evidence for name in e.facts}
    assert not facts & {"adverse_media", "documented_source_of_funds"}
    assert any(s.startswith("adverse_media:") for s in skipped)


@pytest.mark.parametrize("empty", [None, "", "absent"])
def test_an_unrecorded_nationality_is_not_a_mismatch(empty):
    record = load("screening", "record")
    listed = record["entities"][1]["attributes"]
    listed.pop("nationality") if empty == "absent" else listed.update(nationality=empty)
    case, skipped = build_case(record, STORE)
    assert "nationality_match" not in {name for e in case.evidence for name in e.facts}
    assert any(s.startswith("nationality_match:") for s in skipped)
