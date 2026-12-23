"""A fact built from a record that does not say what its name promises is unknown, never a difference."""
from datetime import datetime

import pytest

from nyaya_verify.builtin import builtin_features, builtin_names, load_builtin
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
    (("passport", "000000"), ("passport", "000000"), None),
    (("passport", "Not provided"), ("passport", "Not Provided"), None),
    (("passport", "XXXX"), ("passport", "B2"), None),
    (("passport", "000123"), ("passport", "000123"), True),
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


# Every screening pack in this tree: the public export ships fewer of them than the private one.
@pytest.mark.parametrize("name", [n for n in builtin_names() if n.startswith("screening")])
def test_every_screening_pack_holds_an_id_mismatch_for_a_person(name):
    pack = load_builtin(name)
    mismatch = {r.id for r in pack.rules if r.id.startswith("SCR-ID-MISMATCH")}
    assert mismatch and mismatch <= set(pack.hold_only)


@pytest.mark.parametrize("customer, listed", [
    ("1946-03-12", "1964-03-12"),                       # decade digits swapped
    ("1967-03-12", "1964-03-12"),                       # one wrong year digit
    ("1964-03-12", "1960-01-01"),                       # 1 January placeholder
    ("1964-12-03", "1964-03-12"),                       # day and month swapped
    ("1964-03-12", ["1990-07-05", "1964"]),             # a partial listed date could be the right one
])
def test_a_date_conflict_a_recording_error_explains_does_not_clear(customer, listed):
    from nyaya_verify.synth.gold import build_gold
    pack, case = _hit({"dob": customer}, {"dob": listed, "aliases": []})
    assert build_gold(case, pack) is None


# The reviewer's cases on PR 741: none is a date that can rule anyone out of being born on 1968-05-17.
@pytest.mark.parametrize("listed", ["1900-00-00", "1899-12-30", "1990-13-45", "1990-11-02 or 1968-05-17", "1975-12-31",
                                    "1990-02-30", "1410-07-09", "1990-11-02 approx"])
def test_a_list_date_that_is_not_one_real_date_never_clears(listed):
    mine, theirs = {"dob": "1968-05-17"}, {"dob": listed}
    for s, c in ((mine, theirs), (theirs, mine)):
        assert identity.dob_conflict(s, c, {}, NOW) is not True


@pytest.mark.parametrize("value", ["1968-05-17", "1968-05-17T00:00:00Z", "1968-05-17 00:00", datetime(1968, 5, 17)])
def test_a_time_suffix_does_not_make_a_date_partial(value):
    assert identity.dob_exact({"dob": value}, {"dob": "1968-05-17"}, {}, NOW) is True


def test_an_unexplained_date_conflict_clears_only_when_the_nationality_differs_too():
    from nyaya_verify.synth.gold import build_gold
    for nationality, expected in (("FR", "clear"), ("IN", None)):       # the entry's country is what `_hit` lists
        pack, case = _hit({"dob": "1991-07-25", "nationality": nationality},
                          {"dob": "1964-03-12", "aliases": [], "nationality": "IN"})
        g = build_gold(case, pack)
        assert (g.nigamana.decision if g else None) == expected


@pytest.mark.parametrize("name", [n for n in builtin_names() if n.startswith("screening")])
def test_no_screening_pack_clears_on_a_date_without_the_conflict_fact_even_backdated(name):
    from nyaya_verify.builtin import load_builtin
    for rule in load_builtin(name).rules:
        attrs = {c.attr for c in rule.when.all}
        if rule.conclusion.value == "non_match" and "dob_gap_years" in attrs:
            assert "dob_conflict" in attrs and rule.effective_from.year == 2020 and rule.effective_to is None
