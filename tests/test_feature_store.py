"""REQ-P1, REQ-P2: shared feature catalogue, transforms, materialisation, reuse checks."""
from datetime import datetime
from pathlib import Path

import pytest

from nyaya_verify.core.model import Entity
from nyaya_verify.core.pack import DomainPack
from nyaya_verify.features.store import FeatureStore
from nyaya_verify.features.transforms import jaro_winkler, normalise_name

ROOT = Path(__file__).parents[1]
T = datetime(2026, 6, 1)


@pytest.fixture(scope="module")
def fs():
    return FeatureStore.from_yaml(ROOT / "configs" / "features.yaml")


def test_jaro_winkler_basics():
    assert jaro_winkler("martha", "marhta") == pytest.approx(0.961, abs=1e-3)
    assert jaro_winkler("abc", "abc") == 1.0
    assert jaro_winkler("", "abc") == 0.0


def test_name_normalisation_handles_honorifics_order_and_diacritics():
    assert normalise_name("Dr. Mehmet  Yılmaz") == normalise_name("YILMAZ, Mehmet")


def test_catalogue_loads_and_types(fs):
    f = fs.get("name_similarity")
    assert f.pramana == "upamana" and f.transform == "name_similarity"
    assert {"screening", "aml"} <= set(f.domains)


def test_materialise_screening_features(fs):
    cust = Entity(id="C1", kind="customer", attributes={
        "name": "Mehmet Yilmaz", "dob": "1970-03-02", "nationality": "TR", "id_number": "X1"})
    listed = Entity(id="L1", kind="list_entry", attributes={
        "name": "YILMAZ, Mehmet", "dob": "1975-03-02", "nationality": "SY", "id_number": "Z9",
        "aliases": ["Mohammed Yilmaz"]})
    ev = fs.materialise(["name_similarity", "dob_gap_years", "nationality_match",
                         "id_number_match", "alias_evidence"],
                        subject=cust, counterpart=listed, t=T)
    facts = {k: v for e in ev for k, v in e.facts.items()}
    assert facts["name_similarity"] == pytest.approx(1.0)
    assert facts["dob_gap_years"] == 5
    assert facts["nationality_match"] is False and facts["id_number_match"] is False
    assert facts["alias_evidence"] is False
    e = next(e for e in ev if "name_similarity" in e.facts)
    assert e.pramana == "upamana" and e.source == "fs:name_similarity@1" and e.subject == "C1"


def test_materialise_transaction_features(fs):
    acct = Entity(id="A1", kind="account", attributes={
        "opened": "2026-04-01", "country": "PA", "declared_monthly_income": 3000,
        "transactions": [
            {"ts": "2026-05-20", "amount": 9500, "type": "cash_in", "counterparty": "x"},
            {"ts": "2026-05-21", "amount": 9800, "type": "cash_in", "counterparty": "x"},
            {"ts": "2026-05-22", "amount": 9900, "type": "cash_in", "counterparty": "x"},
            {"ts": "2026-05-23", "amount": 28000, "type": "wire_out", "counterparty": "y"},
        ]})
    ev = fs.materialise(["cash_near_threshold_30d", "pass_through_ratio", "account_age_days",
                         "high_risk_jurisdiction", "activity_matches_profile"], subject=acct, t=T)
    facts = {k: v for e in ev for k, v in e.facts.items()}
    assert facts["cash_near_threshold_30d"] == 3
    assert facts["pass_through_ratio"] == pytest.approx(28000 / 29200, abs=1e-3)
    assert facts["account_age_days"] == 61
    assert facts["high_risk_jurisdiction"] is True
    assert facts["activity_matches_profile"] is False


def test_unknown_feature_raises(fs):
    with pytest.raises(KeyError):
        fs.get("nope")


def test_pack_feature_check(fs, pack):
    assert fs.unknown_features(pack) == []
    pack.rules[0].when.all[0].attr = "mystery"
    assert fs.unknown_features(pack) == ["mystery"]


def test_reuse_report(fs):
    rep = fs.reuse_report()
    assert "name_similarity" in rep["shared"]
    assert rep["by_domain"]["fraud"]
