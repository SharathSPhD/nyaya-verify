import pytest

pytest.importorskip("nyaya_verify")

from fintwin import ecosystem  # noqa: E402
from fintwin.release import build, config_for  # noqa: E402


def test_adaptive_world_uses_the_monitor_and_logs_every_slot():
    seen = []

    def stub(txns, income):                      # a replaceable monitor: alerts only on transactions of trade documents typologies' accounts is not known here, so alert on large wires
        seen.append(len(txns))
        return {t.id: {"stub_large_wire"} for t in txns if t.amount > 150_000}
    w = build(config_for("tiny", seed=7, adaptive=True), monitor=stub)
    ad = w.adaptation
    assert seen and len(seen) <= ad["epochs"]
    flagged = {x["scheme_id"] for x in ad["log"] if x["caught"]}
    by_scheme = {s["scheme_id"]: s for s in w.led.schemes}
    tx = {t["txn_id"]: t for t in w.led.txns}
    for x in ad["log"]:
        s = by_scheme[x["scheme_id"]]
        expect = any(tx[t]["amount"] > 150_000 for t in s["txn_ids"])
        assert bool(x["caught"]) == expect                     # the log reflects the injected monitor's decisions exactly
        assert s["style"] == x["style"]
    assert flagged <= set(by_scheme)
    assert ecosystem.checks(w)["total_violations"] == 0


def test_adaptive_run_is_deterministic_and_static_default_is_unchanged():
    a = build(config_for("tiny", seed=7, adaptive=True))
    b = build(config_for("tiny", seed=7, adaptive=True))
    assert [t["txn_id"] for t in a.led.txns] == [t["txn_id"] for t in b.led.txns]
    assert a.adaptation["log"] == b.adaptation["log"]
    s = build(config_for("tiny", seed=7))
    assert not hasattr(s, "adaptation")


def test_per_bank_visibility_hides_cross_bank_patterns():
    from datetime import datetime

    from fintwin.adaptation import per_bank
    from nyaya_verify.regtech.aml import Txn

    t = datetime(2026, 1, 1)
    txns = [Txn("t1", t, "A1", "B1", 10.0, "wire"), Txn("t2", t, "A1", "A2", 10.0, "wire"), Txn("t3", t, "B1", "B2", 10.0, "wire")]
    seen = {}

    def base(view, inc):
        seen.setdefault("calls", []).append(sorted(x.id for x in view))
        return {x.id: {"s"} for x in view if x.amount > 5}
    out = per_bank(base, {"A1": "bankA", "A2": "bankA", "B1": "bankB", "B2": "bankB"})(txns, {"A1": 1.0, "B1": 2.0})
    assert sorted(seen["calls"]) == [["t1", "t2"], ["t1", "t3"]]       # t1 crosses banks and is seen by both; t2 only by A, t3 only by B
    assert set(out) == {"t1", "t2", "t3"}


def test_live_monitor_runs_through_the_adaptive_loop():
    pytest.importorskip("nyaya_verify.live.monitor")
    w = build(config_for("tiny", seed=7, adaptive=True, monitor="live", per_bank=True))
    assert w.adaptation["log"] and ecosystem.checks(w)["total_violations"] == 0


def test_attack_strategy_hook_controls_typology_mix():
    from collections import Counter
    from fintwin.release import build, config_for
    from fintwin.typologies import ALL_TYPOLOGIES as A
    w = build(config_for("tiny", 3, attack={"weights": {A[0]: 1.0}, "soph": 0.9}))
    assert set(t["typology"] for t in w.led.txns if t["label"]) == {A[0], "sanctions_evasion"}
