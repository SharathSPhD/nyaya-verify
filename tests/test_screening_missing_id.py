"""A clearance is not accepted while the list's identity number has nothing to be compared with."""
import json
from datetime import datetime
from pathlib import Path

import pytest

from nyaya_verify.builtin import load_builtin
from nyaya_verify.core import identity
from nyaya_verify.core.model import Argument, Case
from nyaya_verify.sdk import Nyaya

EXAMPLE = Path(__file__).parents[1] / "examples" / "screening"
CLEARING = {"dob_far_apart": True, "alias_evidence": False, "nationality_match": False}
FACTS = {**CLEARING, "dob_exact": False, "dob_conflict": True, "dob_unconfirmed_same_year": False,
         "name_similarity": 1.0, "dob_gap_years": 33}
NUMBER = ("national_id", "A1234567")


def _record(attributes, number):
    for key, value in zip(("id_type", "id_number"), number or (None, None)):
        if value is not None:
            attributes[key] = value


def _verify(list_id, customer_id, extra=(), pack="screening"):
    case = json.loads((EXAMPLE / "case.json").read_text())
    customer, listed = (e["attributes"] for e in case["entities"])
    customer.update(name=listed["name"], dob="1940-01-02")
    for entity_id, kind, number in extra:
        attributes = dict(customer if kind == "customer" else listed)
        attributes.pop("id_type", None), attributes.pop("id_number", None)
        _record(attributes, number)
        case["entities"].append({"id": entity_id, "kind": kind, "attributes": attributes})
    _record(customer, customer_id)
    _record(listed, list_id)
    for e in case["evidence"]:
        e["facts"].update({k: FACTS[k] for k in e["facts"] if k in FACTS})
    rules = load_builtin(pack)
    argument = json.loads((EXAMPLE / "argument_good.json").read_text())
    version = max(r.version for r in rules.rule_store().rules if r.id == "SCR-DOB-NONMATCH")
    argument.update(
        pratijna={"subject": "C", "predicate": "identity", "value": "non_match"}, narrative="",
        udaharana=[{"rule_id": "SCR-DOB-NONMATCH", "version": version}],
        nigamana={"decision": rules.decision_for("identity", "non_match")},
        hetu=[{"id": f"h{i}", "subject": "C", "attr": k, "value": v, "evidence_refs": [f"fs:{k}:C:L"]}
              for i, (k, v) in enumerate(CLEARING.items(), 1)])
    return Nyaya().verify(pack, Case.model_validate(case), Argument.model_validate(argument))


def _held(result):
    assert not result.accepted
    assert any("no id_number to compare" in m for m in result.trace.unchecked)


@pytest.mark.parametrize("customer", [
    None, ("passport", "A1234567"), ("national_id", "-"), ("national_id", " "), ("national_id", "N/A"),
    ("national_id", "unknown"), ("national_id", "000000")])
def test_a_clearance_is_held_when_the_listed_number_cannot_be_compared(customer):
    _held(_verify(NUMBER, customer))


def test_a_placeholder_does_not_stand_in_when_the_list_states_no_document_type():
    _held(_verify((None, "A1234567"), ("national_id", "-")))


@pytest.mark.parametrize("extra", [
    [("L2", "list_entry", None)],                  # a second list entry without a number
    [("C2", "customer", ("national_id", "Z7654321"))],   # another customer record that has one
])
def test_an_added_entity_does_not_hide_the_gap(extra):
    _held(_verify(NUMBER, None, extra))


@pytest.mark.parametrize("list_id,customer", [
    (None, None), (None, NUMBER), (("national_id", "N/A"), None),
    (NUMBER, ("national_id", "Z7654321"))])
def test_nothing_to_compare_or_two_different_numbers_are_unchanged(list_id, customer):
    assert _verify(list_id, customer).accepted


@pytest.mark.parametrize("filler", ["N/A", "unknown", "-", " ", "000000", "XXXXXXXX"])
def test_a_placeholder_is_never_a_different_number(filler):
    real, empty = {"id_type": "national_id", "id_number": "A1234567"}, {"id_type": "national_id", "id_number": filler}
    at = datetime(2026, 1, 1)
    for compare in (identity.id_number_other, identity.id_number_conflict):
        assert compare(real, empty, {}, at) is None and compare(empty, real, {}, at) is None
