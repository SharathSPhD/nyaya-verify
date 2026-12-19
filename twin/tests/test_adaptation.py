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
