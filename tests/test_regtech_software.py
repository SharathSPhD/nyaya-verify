"""Software tier: name matching, AML scenarios + graph algorithms, fraud rules."""
from datetime import datetime as D
from datetime import timedelta as TD

import pytest

from nyaya_verify.regtech import AMLMonitor, Event, FraudEngine, Screener, Txn, WatchEntry
from nyaya_verify.regtech import textsim as T

T0 = D(2026, 3, 1)


# ------------------------------------------------------------------ text similarity
def test_edit_distances_known_values():
    assert T.levenshtein("kitten", "sitting") == 3
    assert T.damerau_levenshtein("ca", "ac") == 1 and T.levenshtein("ca", "ac") == 2
    assert T.levenshtein("", "abc") == 3 and T.levenshtein("same", "same") == 0


def test_jaro_winkler_reference_values():
    assert T.jaro_winkler("MARTHA", "MARHTA") == pytest.approx(0.9611, abs=1e-3)
    assert T.jaro_winkler("DWAYNE", "DUANE") == pytest.approx(0.84, abs=1e-2)
    assert T.jaro_winkler("abc", "xyz") == 0.0


def test_soundex_reference_values():
    assert T.soundex("Robert") == T.soundex("Rupert") == "R163"
    assert T.soundex("Tymczak") == "T522" and T.soundex("Pfister") == "P236"


def test_metaphone_and_double_metaphone():
    assert T.metaphone("Knight") == "NKT" and T.metaphone("Hello") == "HL"
    assert T.metaphone("Smith") == T.metaphone("Smyth")
    p, s = T.double_metaphone("Schmidt")
    assert p != s                                   # Germanic alternate
    assert T.double_metaphone("")[0] == ""


def test_transliteration_and_normalisation():
    assert T.normalize("Владимир Путин") == "vladimir putin"
    assert T.normalize("Dr. José O'Neil") == "jose oneil"
    assert T.normalize("Mohammed Al-Gaddafi") == T.normalize("Muhammad al Kadhafi") or \
        T.jaro_winkler(T.normalize("Mohammed Gaddafi"), T.normalize("Muhammad Kadhafi")) > 0.8


def test_token_measures():
    assert T.token_set_sim("John Smith", "Smith John Michael") == pytest.approx(1.0, abs=0.01)
    assert T.token_set_sim("John Smith", "Smith") <= 0.85            # lone shared token is capped
    assert T.best_token_alignment("Vladimir Putin", "Putin Vladimir") == pytest.approx(1.0)
    assert T.phonetic_match("Sergey Ivanov", "Sergei Ivanoff") == 1.0
    assert T.phonetic_match("John Smith", "Mary Jones") == 0.0
    assert T.ngram_jaccard("abc", "abc") == 1.0


# ------------------------------------------------------------------ screening
@pytest.fixture(scope="module")
def screener():
    return Screener([
        WatchEntry("W1", "Muammar Gaddafi", "sanctions", "1942-06-07", "LY", ["Muammar Al-Qadhafi"]),
        WatchEntry("W2", "Vladimir Putin", "pep", "1952-10-07", "RU"),
        WatchEntry("W3", "Acme Trading Ltd", "sanctions", None, "IR"),
        WatchEntry("W4", "John Smith", "adverse", "1970-01-01", "GB")])


def test_screening_matches_variants_and_scripts(screener):
    assert screener.screen("Владимир Путин", "1952-10-07", "RU")[0].entry_id == "W2"
    h = screener.screen("Muammar Kadhafi", None, "LY")
    assert h and h[0].entry_id == "W1"
    assert screener.screen("Acme Trading GmbH")[0].entry_id == "W3"       # legal suffix ignored


def test_screening_clears_unrelated_and_uses_dob(screener):
    assert screener.screen("Mary Jones") == []
    good = screener.screen("Vladimir Putin", "1952-10-07", "RU")[0]
    bad = screener.screen("Vladimir Putin", "1990-01-01", "US")
    assert good.band == "alert" and (not bad or bad[0].score < good.score - 0.1)
    assert good.dob_match is True and set(good.components) >= {"jaro_winkler", "phonetic", "alignment"}


def test_screening_alias_and_explanation(screener):
    h = screener.screen("Muammar Al Qadhafi")[0]
    assert h.matched_alias and h.to_dict()["components"]


def test_screening_is_deterministic_and_config_driven():
    from nyaya_verify.regtech import ScreeningConfig
    e = [WatchEntry("W", "Jon Smyth")]
    strict = Screener(e, ScreeningConfig.from_dict({"alert_threshold": 0.99, "review_threshold": 0.98}))
    lax = Screener(e, ScreeningConfig.from_dict({"alert_threshold": 0.8, "review_threshold": 0.7}))
    assert strict.screen("John Smith") == [] and lax.screen("John Smith")
    assert lax.screen("John Smith")[0].score == lax.screen("John Smith")[0].score


# ------------------------------------------------------------------ AML
def kinds(alerts):
    return {a.scenario for a in alerts}


def test_structuring_detected_and_not_for_one_off():
    m = AMLMonitor()
    tx = [Txn(f"S{i}", T0 + TD(days=i), "EXT", "A", 9500, "cash_deposit") for i in range(4)]
    a = [x for x in m.analyze(tx) if x.scenario == "structuring"]
    assert a and a[0].account == "A" and a[0].txn_ids == ["S0", "S1", "S2", "S3"]
    assert "structuring" not in kinds(m.analyze(tx[:2]))
    spread = [Txn(f"T{i}", T0 + TD(days=20 * i), "EXT", "A", 9500, "cash_deposit") for i in range(4)]
    assert "structuring" not in kinds(m.analyze(spread))


def test_pass_through_requires_quick_outflow():
    m = AMLMonitor()
    fast = [Txn("P1", T0, "X", "B", 20000), Txn("P2", T0 + TD(hours=5), "B", "Y", 19000)]
    slow = [Txn("P1", T0, "X", "B", 20000), Txn("P2", T0 + TD(days=30), "B", "Y", 19000)]
    assert "pass_through" in kinds(m.analyze(fast)) and "pass_through" not in kinds(m.analyze(slow))


def test_fan_in_out_and_velocity():
    m = AMLMonitor()
    fi = [Txn(f"F{i}", T0 + TD(hours=i), f"S{i}", "H", 300) for i in range(6)]
    assert any(a.scenario == "fan_in" and a.account == "H" for a in m.analyze(fi))
    fo = [Txn(f"O{i}", T0 + TD(hours=i), "H", f"R{i}", 300) for i in range(6)]
    assert any(a.scenario == "fan_out" for a in m.analyze(fo))
    big = [Txn(f"V{i}", T0 + TD(minutes=i), "Q", "Z", 5000) for i in range(25)]
    assert "velocity" in kinds(m.analyze(big))


def test_card_payments_are_ignored():
    m = AMLMonitor()
    tx = [Txn(f"C{i}", T0 + TD(hours=i), f"S{i}", "H", 300, "card") for i in range(8)]
    assert m.analyze(tx) == []


def test_round_trip_and_layering_chain():
    m = AMLMonitor()
    cyc = [Txn("C1", T0, "R1", "R2", 5000), Txn("C2", T0 + TD(days=1), "R2", "R3", 5000),
           Txn("C3", T0 + TD(days=2), "R3", "R1", 4900)]
    rt = [a for a in m.analyze(cyc) if a.scenario == "round_trip"]
    assert rt and set(rt[0].details["accounts"]) == {"R1", "R2", "R3"}
    # reverse time order is not a cycle of flow
    back = [Txn("C1", T0 + TD(days=2), "R1", "R2", 5000), Txn("C2", T0 + TD(days=1), "R2", "R3", 5000),
            Txn("C3", T0, "R3", "R1", 4900)]
    assert "round_trip" not in kinds(m.analyze(back))
    chain = [Txn(f"L{i}", T0 + TD(hours=6 * i), f"N{i}", f"N{i + 1}", 8000 - 100 * i) for i in range(4)]
    lc = [a for a in m.analyze(chain) if a.scenario == "layering_chain"]
    assert lc and lc[0].details["hops"] == 4 and lc[0].account == "N0"


def test_pagerank_and_components():
    m = AMLMonitor()
    tx = [Txn(f"T{i}", T0, f"S{i}", "HUB", 100) for i in range(5)] + [Txn("X", T0, "P", "Q", 50)]
    pr = m.pagerank(tx)
    assert max(pr, key=pr.get) == "HUB" and abs(sum(pr.values()) - 1) < 1e-9
    comps = m.components(tx)
    assert len(comps) == 2 and "HUB" in comps[0]


def test_profile_mismatch_and_features():
    m = AMLMonitor()
    tx = [Txn(f"I{i}", T0 + TD(days=i), "EXT", "A", 20000) for i in range(30)]
    assert any(a.scenario == "profile_mismatch" for a in m.analyze(tx, {"A": 2000}))
    f = m.account_features(tx, "A", 2000)
    assert f["n_in"] == 30 and f["income_ratio"] > 100 and "rule_profile_mismatch" not in f


# ------------------------------------------------------------------ fraud
def hist(n=3):
    return [Event(f"h{i}", D(2026, 1, 1, 9 + i), "K1", 45, "FR", "D1") for i in range(n)]


def test_fraud_clean_event_allowed():
    r = FraudEngine().score(Event("e", D(2026, 1, 1, 14), "K1", 50, "FR", "D1"), hist(), 45)
    assert r.rules == [] and not r.block


def test_fraud_impossible_travel_blocks():
    e = Event("e", D(2026, 1, 1, 12), "K1", 60, "JP", "D1")
    r = FraudEngine().score(e, hist(), 45)
    assert "impossible_travel" in r.rules and r.block


def test_fraud_amount_device_country_signals():
    e = Event("e", D(2026, 1, 3, 12), "K1", 900, "FR", "D9", "cnp", "4829")
    r = FraudEngine().score(e, hist(), 45)
    assert {"amount_extreme", "new_device", "cnp_new_device", "high_risk_mcc"} <= set(r.rules)
    assert 0 < r.rule_score <= 1


def test_fraud_velocity_and_shared_device_ring():
    h = [Event(f"v{i}", D(2026, 1, 1, 12, i), "K1", 20, "FR", "D1") for i in range(6)]
    e = Event("e", D(2026, 1, 1, 12, 30), "K1", 20, "FR", "D1")
    assert "velocity_1h" in FraudEngine().score(e, h, 20).rules
    ring = FraudEngine().score(Event("e", D(2026, 1, 1, 14), "K1", 20, "FR", "D1"), hist(), 45,
                               {"D1": {"K1", "K2", "K3"}})
    assert "shared_device_ring" in ring.rules and ring.block


def test_geo_distance():
    from nyaya_verify.regtech.fraud import haversine_km
    assert haversine_km((48.85, 2.35), (51.5, -0.12)) == pytest.approx(344, abs=5)   # Paris-London


def test_cash_aggregation_and_slow_relay_and_behaviour_change():
    from datetime import datetime, timedelta

    from nyaya_verify.regtech.aml import AMLConfig, AMLMonitor, Txn
    t0 = datetime(2026, 1, 1)
    mon = AMLMonitor(AMLConfig(chain_max_gap_days=5.0))
    # six sub-threshold cash deposits (no near-threshold band) that together pass the reporting threshold
    dep = [Txn(f"d{i}", t0 + timedelta(days=i), f"D{i}", "ACC", 2100.0, "cash_deposit") for i in range(6)]
    assert any(a.scenario == "structuring" and a.details.get("mode") == "cash_aggregation" for a in mon.analyze(dep))
    # a relay chain with 4-day gaps and decaying amounts spread over 16 days (too slow for the 7-day window)
    chain = [Txn(f"c{i}", t0 + timedelta(days=4 * i), f"N{i}", f"N{i + 1}", 20000.0 * 0.93 ** i, "wire") for i in range(5)]
    assert any(a.scenario == "layering_chain" for a in mon.analyze(chain))
    assert not any(a.scenario == "layering_chain" for a in AMLMonitor().analyze(chain))
    # an account with a stable small history that suddenly sends a very large amount to new counterparties
    hist = [Txn(f"h{i}", t0 + timedelta(days=i), "X", "Y", 100.0 + i, "wire") for i in range(8)]
    jump = [Txn(f"j{i}", t0 + timedelta(days=9, hours=i), "X", f"Z{i}", 5000.0, "wire") for i in range(4)]
    assert any(a.scenario == "behaviour_change" and a.account == "X" for a in mon.analyze(hist + jump))
