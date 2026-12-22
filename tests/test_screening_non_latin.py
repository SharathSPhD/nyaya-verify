"""A name the score cannot compare (non-Latin script) gives no name fact, so no rule clears it on the name."""
from datetime import datetime

import pytest

from nyaya_verify.builtin import load_builtin
from nyaya_verify.features.transforms import get_transform

T = datetime(2026, 3, 31, 12)


@pytest.mark.parametrize("customer", ["مريم الكعبي", "Мария Иванова", "Maryam الكعبي", "Ɓello Ɗanjuma", "", "12345", "Sheikh", "Mr"])
def test_a_name_that_cannot_be_compared_is_never_cleared_as_a_weak_name(customer):
    s, listed = {"name": customer, "dob": "1980-05-04"}, {"name": "Maryam Al-Kaabi", "dob": "1980-05-04", "aliases": []}
    facts = {n: get_transform(n)(s, listed, {}, T) for n in ("name_similarity", "alias_evidence", "dob_gap_years")}
    assert facts["name_similarity"] is None and facts["alias_evidence"] is None
    facts = {k: v for k, v in facts.items() if v is not None}
    assert not [r for r in load_builtin("screening").rules if r.in_force(T) and r.satisfied_by(facts)]


def test_latin_names_with_accents_and_year_only_dates_still_work():
    assert get_transform("name_similarity")({"name": "José Müller"}, {"name": "Jose Muller"}, {}, T) == 1.0
    assert get_transform("dob_gap_years")({"dob": "1993"}, {"dob": "1993-02-01"}, {}, T) is None


@pytest.mark.parametrize("written,plain", [("Ðorđe Ħaxhiu", "Dorde Haxhiu"), ("Paweł Łoś", "Pawel Los"), ("Sa\u02bfid Œuf", "Said Oeuf")])
def test_latin_letters_without_a_decomposition_are_kept(written, plain):
    assert get_transform("name_similarity")({"name": written}, {"name": plain}, {}, T) == 1.0


def test_the_record_recompute_is_on_for_every_shipped_identity_pack():
    """A caller picks the pack, so no shipped pack with an identity predicate may switch the check off."""
    from nyaya_verify.builtin import builtin_names, load_builtin
    identity = [n for n in builtin_names() if "identity" in load_builtin(n).predicates]
    assert identity and all(n.startswith("screening") for n in identity)
    for name in identity:
        assert load_builtin(name).recompute_to_clear is None or name == "screening_legacy", name
