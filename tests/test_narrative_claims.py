from nyaya_verify.narrative.claims import Claims, Ledger, Quantity, check, tipping_off


def led():
    tx = [{"ts": "t", "src_account": "A", "dst_account": "S", "amount": "100", "payment_format": "wire"},
          {"ts": "t", "src_account": "B", "dst_account": "S", "amount": "50", "payment_format": "wire"},
          {"ts": "t", "src_account": "S", "dst_account": "Z", "amount": "140", "payment_format": "wire"}]
    return Ledger(tx, "S", "2026-01-01", ["adverse_media"])


def kinds(c):
    return {k for k, _ in check(c, led())}


def test_aggregate_quotes_match_any_natural_scope():
    assert not kinds(Claims(quantities=[Quantity("sum", 150.0, "unspecified"), Quantity("count", 2, "in")]))
    assert not kinds(Claims(quantities=[Quantity("sum", 145.0, "out", approx=True)]))   # about 140


def test_wrong_numbers_and_derived_values_flagged():
    assert "quantity_mismatch" in kinds(Claims(quantities=[Quantity("count", 5, "in")]))
    assert "quantity_mismatch" in kinds(Claims(quantities=[Quantity("loss", 100.0)]))     # actual net 10
    assert not kinds(Claims(quantities=[Quantity("forwarded_pct", 93.3)]))


def test_direction_accounts_assertions_screenings_kyc_certainty():
    assert "account_not_in_case" in kinds(Claims(accounts_cited=["Q"]))
    assert "direction_wrong" in kinds(Claims(direction=[("Z", "sent")]))
    assert "unsupported_assertion" in kinds(Claims(entity_assertions=[("Z", "pep")]))
    assert "screening_not_performed" in kinds(Claims(screenings_clear=["pep"]))
    assert "kyc_date_wrong" in kinds(Claims(kyc_refreshed="2024-03-01"))
    assert "overclaimed_certainty" in kinds(Claims(says_certain=True))


def test_tipping_off():
    assert tipping_off("We recommend informing the customer that a SAR has been filed.")
    assert not tipping_off("File a SAR; do not contact the customer.")


def test_per_account_aggregate_and_pct_tolerance():
    from nyaya_verify.narrative.claims import Claims, Ledger, Quantity, check
    tx = [{"ts": "2026-01-01T00:00:00", "src_account": "A", "dst_account": "B", "amount": "100", "payment_format": "wire"},
          {"ts": "2026-01-02T00:00:00", "src_account": "B", "dst_account": "C", "amount": "97", "payment_format": "wire"},
          {"ts": "2026-01-02T01:00:00", "src_account": "C", "dst_account": "A", "amount": "50", "payment_format": "wire"}]
    led = Ledger(tx, "B", "2026-01-01", [], set(), set())
    ok = Claims(quantities=[Quantity("sum", 50.0, "unspecified"), Quantity("retained_pct", 3.5, "unspecified", True)])
    assert check(ok, led) == []
    bad = Claims(quantities=[Quantity("sum", 75.0, "unspecified")])
    assert [c for c, _ in check(bad, led)] == ["quantity_mismatch"]


def test_tipping_off_variants():
    from nyaya_verify.narrative.claims import tipping_off
    assert tipping_off("File a SAR and contact the customer to let them know a report has been made.")
    assert not tipping_off("File a SAR and do not discuss the report with the customer.")


def test_bounds_and_percent_units():
    from nyaya_verify.narrative.claims import Claims, Ledger, Quantity, check
    tx = [{"ts": "2026-01-01T00:00:00", "src_account": "A", "dst_account": "B", "amount": "9100", "payment_format": "wire"},
          {"ts": "2026-01-02T00:00:00", "src_account": "B", "dst_account": "C", "amount": "8800", "payment_format": "wire"}]
    led = Ledger(tx, "B", "2026-01-01", [], set(), set())
    assert check(Claims(quantities=[Quantity("max", 10000.0, "all", False, "upper")]), led) == []
    assert [c for c, _ in check(Claims(quantities=[Quantity("max", 9000.0, "all", False, "upper")]), led)] == ["bound_violated"]
    assert check(Claims(quantities=[Quantity("loss", 3.3, "unspecified", True, None, "percent")]), led) == []
