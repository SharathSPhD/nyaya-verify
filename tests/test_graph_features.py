from nyaya_verify.features.graph import flow_facts, ownership_hops, price_ratio


def tx(i, a, b, amt, h, fmt="wire", ca="X", cb="Y"):
    return {"ts": f"2026-01-01T{h:02d}:00:00", "src_account": a, "dst_account": b, "amount": str(amt),
            "payment_format": fmt, "src_country": ca, "dst_country": cb}


def test_cycle_and_pass_through():
    f = flow_facts([tx(0, "a", "b", 100, 0), tx(1, "b", "c", 95, 1), tx(2, "c", "a", 90, 2)])
    assert f["cycle_length"] == 3 and f["pass_through_ratio"] >= 0.9 and f["median_hold_hours"] == 1.0


def test_fan_in_without_forwarding_has_zero_pass_through():
    f = flow_facts([tx(i, f"s{i}", "hub", 50, i) for i in range(8)])
    assert f["fan_in_width"] == 8 and f["pass_through_ratio"] == 0.0


def test_cash_just_below_threshold_then_onward_wire():
    t = [tx(i, "a", "a", 7000, i, "cash_deposit") for i in range(4)] + [tx(5, "a", "z", 28000, 5)]
    f = flow_facts(t)
    assert f["cash_below_threshold_share"] == 1.0 and f["onward_to_cash_ratio"] == 1.0


def test_price_ratio_and_ownership():
    assert price_ratio([tx(0, "a", "b", 40000, 0)], 8000) == 5.0
    assert ownership_hops([("W", "M"), ("M", "F")], "F", {"W"}) == 2
    assert ownership_hops([("M", "F")], "F", {"W"}) == 0
