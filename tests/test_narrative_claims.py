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
