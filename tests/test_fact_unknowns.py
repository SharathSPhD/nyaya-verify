"""A fact built from a record that does not say what its name promises is unknown, never a difference."""
from datetime import datetime

import pytest

from nyaya_verify.builtin import builtin_features
from nyaya_verify.core import identity
from nyaya_verify.core.model import Entity

ID = {"attr": "id_number", "same_kind": "id_type"}
NOW = datetime(2026, 6, 1)


@pytest.mark.parametrize("mine, theirs, expected", [
    (("passport", "A1"), ("passport", "a1"), True),
    (("passport", "AB 12-34"), ("passport", "ab1234"), True),          # spacing and hyphens
    (("passport", "A1"), ("Passport No.", "A1"), True),                # one type, written two ways
    ((None, "A1"), ("passport", "A1"), True),                          # same number, type not recorded
    ((None, "A1"), (None, "A1"), True),
    (("passport", "A1"), ("Passport ", "B2"), False),
    (("passport", "A1"), ("national_id", "B2"), None),                 # different documents
    (("passport", "A1"), ("national_id", "A1"), None),
    ((None, "A1"), ("passport", "B2"), None),                          # one type not recorded
    (("passport", "A1"), (None, "B2"), None),
    ((None, "A1"), (None, "B2"), None),
    (("passport", None), ("passport", "B2"), None),
    (("passport", "A1"), ("passport", "N/A"), None),                   # placeholders are not numbers
    (("passport", "A1"), ("passport", "-"), None),
    (("passport", "unknown"), ("passport", "B2"), None),
])
def test_id_numbers_differ_only_within_one_stated_document_type(mine, theirs, expected):
    rec = lambda kind, number: {"id_type": kind, "id_number": number}
    assert identity.attr_equal(rec(*mine), rec(*theirs), ID, NOW) is expected


def test_a_list_entry_without_an_aliases_field_is_unknown():
    assert identity.alias_evidence({"name": "Omar Haddad"}, {"name": "Sami Khoury"}, {}, NOW) is None
    assert identity.alias_evidence({"name": "Omar Haddad"}, {"name": "Sami Khoury", "aliases": []}, {}, NOW) is False


def _hit(subject, entry):
    from nyaya_verify import intake
    from nyaya_verify.builtin import load_builtin, builtin_features
    pack = load_builtin("screening")
    case, _ = intake.build_case({"id": "c", "domain": "screening", "decision_time": "2026-06-01T00:00:00", "meta": {"subject": "C", "predicate": "identity"},
                                 "entities": [{"id": "C", "kind": "customer",
                                               "attributes": {"name": "Omar Haddad", "dob": "1980-05-05", **subject}},
                                              {"id": "L", "kind": "list_entry", "attributes": {"name": "Omar Haddad", **entry}}]},
                                builtin_features())
    return pack, case


def _clear(case):
    from nyaya_verify.core.model import Argument, Nigamana, Pratijna
    return Argument(case_id="c", pratijna=Pratijna(subject="C", predicate=case.meta["predicate"], value="non_match"),
                    hetu=[], udaharana=[], nigamana=Nigamana(decision="clear"))


@pytest.mark.parametrize("subject_id, entry", [
    ({"id_type": "national_id", "id_number": "N7"}, {"id_type": "passport", "id_number": "P9", "aliases": []}),
    ({"id_number": "N7"}, {"id_type": "passport", "id_number": "P9", "aliases": []}),
    ({"id_number": "N7"}, {"id_number": "P9", "aliases": []}),                                   # no type on either side
    ({"id_type": "passport", "id_number": "N7"}, {"id_type": "passport", "id_number": "P9"}),    # no aliases field
    ({"id_type": "passport", "id_number": "N7"}, {"id_type": "passport", "id_number": "P9", "aliases": []}),   # renewed
    ({"id_type": "passport", "id_number": "N7"}, {"id_type": "passport", "id_number": "N/A", "aliases": []}),
])
@pytest.mark.parametrize("listed_dob", [None, "1980-01-01"])
def test_an_id_number_alone_never_clears_a_name_hit(subject_id, entry, listed_dob):
    from nyaya_verify.core.verifier import Verifier
    from nyaya_verify.synth.gold import build_gold
    pack, case = _hit(subject_id, {**entry, "dob": listed_dob})
    assert build_gold(case, pack) is None                    # nothing decides it: a person does
    assert Verifier(pack).verify(case, _clear(case)).verdict != "accept"


@pytest.mark.parametrize("entry_type", [None, "Passport No.", "travel document"])
def test_the_same_number_is_not_cleared_by_a_far_birth_year_when_the_type_is_loose(entry_type):
    from nyaya_verify.synth.gold import build_gold
    pack, case = _hit({"id_type": "passport", "id_number": "P 123-45"},
                      {"id_type": entry_type, "id_number": "p12345", "dob": "1950-01-01", "aliases": []})
    assert build_gold(case, pack).nigamana.decision == "block_and_report"


def _facts(names, **attributes):
    s = Entity(id="A", kind="account", attributes=attributes)
    ev = builtin_features().materialise(names, subject=s, t=NOW, observed_at=NOW)
    return {k: v for e in ev for k, v in e.facts.items()}


def _tx(kind, amount):
    return {"type": kind, "amount": amount, "ts": "2026-05-20T00:00:00", "counterparty": "X"}


def test_cash_withdrawals_just_under_the_limit_are_counted():
    got = _facts(["cash_near_threshold_30d"], transactions=[_tx("cash_out", 9500)] * 5)
    assert got["cash_near_threshold_30d"] == 5


def test_a_transaction_of_an_unknown_type_leaves_the_ledger_facts_out():
    names = ["cash_near_threshold_30d", "pass_through_ratio", "activity_matches_profile"]
    got = _facts(names, transactions=[_tx("cash_in", 100), _tx("transfer_out", 90000)], declared_monthly_income=1000)
    assert not {k: v for k, v in got.items() if v is not None}


def test_no_history_and_no_earlier_login_are_not_small_numbers():
    got = _facts(["amount_vs_avg_ratio", "geo_velocity_kmh"],
                 event={"amount": 5000, "ts": "2026-06-01T00:00:00", "geo": [51.5, 0.0]})
    assert got.get("amount_vs_avg_ratio") is None and got.get("geo_velocity_kmh") is None
