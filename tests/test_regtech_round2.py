"""Round 2: full Double Metaphone, non-Latin transliteration, case-level typologies, over-invoicing."""
from datetime import datetime as D
from datetime import timedelta as TD
from pathlib import Path

import pytest

from nyaya_verify.regtech import AMLMonitor, RegTech, Screener, Txn, WatchEntry
from nyaya_verify.regtech import textsim as T
from nyaya_verify.regtech.dmetaphone import double_metaphone as dm
from nyaya_verify.regtech.translit import transliterate_script as tr
from nyaya_verify.regtech.typology import BENIGN, LAUNDERING, LAUNDERING_ALL, assess_case

REL = Path(__file__).parents[1] / "dataset" / "releases" / "v0.1-small"


@pytest.mark.parametrize("word,expect", [
    ("Smith", ("SM0", "XMT")), ("Schmidt", ("XMT", "SMT")), ("Jose", ("HS", "HS")), ("Xavier", ("SF", "SFR")),
    ("Michael", ("MKL", "MXL")), ("Czerny", ("SRN", "XRN")), ("Katherine", ("K0RN", "KTRN")),
    ("Walter", ("ALTR", "FLTR")), ("Filipowicz", ("FLPT", "FLPF")), ("Knight", ("NT", "NT")),
    ("Jankelowicz", ("JNKL", "ANKL")), ("Zhang", ("JNK", "JNK"))])
def test_double_metaphone_reference_values(word, expect):
    assert dm(word) == expect


def test_double_metaphone_edges():
    assert dm("") == ("", "") and dm("123") == ("", "")
    assert T.double_metaphone("Müller")[0] == dm("Muller")[0]          # transliterated first


@pytest.mark.parametrize("src,expect", [
    ("نريندر مودي", None), ("김정은", "gim jeong eun"), ("习近平", "xi jinping"), ("王伟", "wang wei"),
    ("きむらたくや", "kimuratakuya"), ("नरेंद्र मोदी", "narendr modi"), ("محمد القذافي", "mhmd al qdhafi")])
def test_script_transliteration(src, expect):
    out = tr(src)
    if expect:
        assert out.strip() == expect
    assert out and all(ord(c) < 0x590 for c in out)                       # nothing left in a foreign script


def test_skeleton_bridges_vowelless_scripts():
    assert T.skeleton("Muhammad") == T.skeleton("محمد")
    assert T.skeleton_sim("Kim Jong Un", "김정은") > 0.9


def test_screening_across_scripts():
    s = Screener([WatchEntry("W1", "Muhammad Al-Qadhafi"), WatchEntry("W2", "Xi Jinping"),
                  WatchEntry("W3", "Kim Jong Un"), WatchEntry("W4", "Narendra Modi")])
    for q, w in [("محمد القذافي", "W1"), ("习近平", "W2"), ("김정은", "W3"), ("नरेंद्र मोदी", "W4")]:
        assert s.screen(q)[0].entry_id == w, q
    assert s.screen("Mary Jones") == []


# ------------------------------------------------------------------ typologies and over-invoicing
T0 = D(2026, 3, 1)


def test_over_invoicing_with_benchmark():
    m = AMLMonitor()
    t = [Txn("I1", T0, "A", "B", 60000), Txn("I2", T0 + TD(days=1), "A", "B", 5000)]
    a = [x for x in m.analyze(t, benchmarks={"I1": 10000, "I2": 4800}) if x.scenario == "over_invoicing"]
    assert [x.txn_ids for x in a] == [["I1"]] and a[0].details["ratio"] == 6.0


def test_typology_candidates_for_payroll_vs_smurfing():
    payroll = [Txn(f"P{i}", T0 + TD(hours=2 * i + (i % 2)), "EMP", f"W{i}", 4000 + 40 * (i % 3), "ACH") for i in range(10)]
    a = assess_case(payroll, AMLMonitor().analyze(payroll))
    assert a.top == "payroll_fan_out" and a.disposition == "clear"
    import random
    r = random.Random(3)
    smurf = [Txn(f"M{i}", T0 + TD(hours=r.random() * 90), f"S{i}", "MULE", r.choice([300, 900, 4000, 9000]), "wire")
             for i in range(14)]
    b = assess_case(smurf, AMLMonitor().analyze(smurf))
    assert b.top == "smurfing_fan_in" and b.disposition == "alert"


@pytest.mark.skipif(not REL.exists(), reason="finsynth release not present")
def test_typologies_on_finsynth_schemes():
    from nyaya_verify.regtech import data as D_
    pairs, med = D_.load_schemes(REL)
    mon = AMLMonitor()
    top1 = alert_l = clear_b = 0
    n_l = n_b = 0
    for s, tx in pairs:
        a = assess_case(tx, mon.analyze(tx), ref_median=med)
        top1 += a.top == s["typology"]
        if s["kind"] == "laundering":
            n_l += 1
            alert_l += a.disposition != "clear"          # alert or review: not auto-cleared
            assert a.top in LAUNDERING_ALL or a.disposition != "alert"
        else:
            n_b += 1
            clear_b += a.disposition == "clear"
    assert top1 / len(pairs) >= 0.65          # twin-only typologies overlap with finsynth's (e.g. smurfing vs mule)
    assert alert_l / n_l >= 0.94 and clear_b / n_b >= 0.6   # recall kept; ambiguous benign goes to review


TWIN = Path(__file__).parents[1] / "twin" / "releases" / "v0.1-tiny"


@pytest.mark.skipif(not TWIN.exists(), reason="twin release not present")
def test_twin_release_through_the_tiers():
    """ABM twin release (finsynth schema + evasion levels): laundering is never auto-cleared."""
    from nyaya_verify.regtech import data as D_
    pairs, med = D_.load_schemes(TWIN)
    mon = AMLMonitor()
    assert pairs
    for s, tx in pairs:
        a = assess_case(tx, mon.analyze(tx), ref_median=med)
        if s["kind"] == "laundering":
            assert a.disposition != "clear", (s["typology"], a.top)
        assert a.typologies and a.top in a.typologies


def test_ambiguous_case_goes_to_review_not_clear():
    from nyaya_verify.regtech.typology import CaseAssessment
    ca = CaseAssessment({}, {}, 0.7, 0.8, "genuine_trade_payment")
    assert ca.disposition == "review"
    assert CaseAssessment({}, {}, 0.3, 0.9, "payroll_fan_out").disposition == "clear"


def test_typology_evidence_in_rt_aml():
    rt = RegTech.from_config({})
    t0 = D(2026, 3, 1)
    tx = [Txn(f"S{i}", t0 + TD(days=i), "EXT", "A", 9500, "cash_deposit") for i in range(4)]
    out = rt.monitor_account("A", tx)
    f = out.evidence("A", t0)[0].facts
    assert f["rt_aml_top_typology"] == "structuring"
    assert f["rt_aml_typologies"][0]["typology"] == "structuring" and f["rt_aml_case_disposition"] == "alert"
    assert set(BENIGN).isdisjoint(LAUNDERING)
