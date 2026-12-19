"""Properties of balance-constrained settlement (the constraint is shared code between the engines, so it is verified as properties, not by docking)."""
import random

from fintwin.settlement import opening_balance, settle

FMTS = ["ACH", "DD", "wire", "card_purchase", "cash_withdrawal", "cash_deposit"]


def _intents(seed, n=3000, accts=40):
    rng = random.Random(seed)
    ids = [f"P{i}" for i in range(accts)] + ["BIZ1", "BIZ2"]
    out = []
    for _ in range(n):
        f = rng.choice(FMTS)
        s = rng.choice(ids)
        t = s if f.startswith("cash") else rng.choice(ids)
        out.append((rng.uniform(0, 100), s, t, rng.lognormvariate(5, 1.2), f))
    return out, {a: opening_balance(2000.0) for a in ids}, {a for a in ids if a.startswith("P")}


def test_constrained_accounts_never_negative_and_money_is_conserved():
    for seed in range(5):
        intents, opening, constrained = _intents(seed)
        ex, dec, st, bal = settle(intents, opening, constrained)
        assert all(bal[a] >= -1e-6 for a in constrained)
        net = sum(a if f == "cash_deposit" else -a if f == "cash_withdrawal" else 0.0 for _, s, t, a, f in ex)
        assert abs(sum(bal.values()) - sum(opening.values()) - net) < 1e-6          # transfers conserve money; only cash moves the total
        assert st["executed"] == len(ex) and st["declined_total"] == len(dec)


def test_executed_never_exceeds_intended_and_time_ordered():
    intents, opening, constrained = _intents(1)
    ex, dec, st, _ = settle(intents, opening, constrained)
    assert [e[0] for e in ex] == sorted(e[0] for e in ex)
    paid = sum(a for *_, a, _f in ex)
    assert paid <= sum(a for _, _, _, a, _ in intents) + 1e-6


def test_dd_with_insufficient_funds_is_returned_not_paid():
    ex, dec, st, bal = settle([(1.0, "P1", "BIZ", 900.0, "DD")], {"P1": 100.0, "BIZ": 0.0}, {"P1"})
    assert not ex and dec[0]["reason"] == "AM04" and bal["P1"] == 100.0


def test_ach_retries_once_then_misses_and_late_income_rescues_retry():
    ex, dec, st, _ = settle([(1.0, "P1", "BIZ", 500.0, "ACH")], {"P1": 100.0, "BIZ": 0.0}, {"P1"})
    assert not ex and dec[0]["reason"] == "missed_payment" and st["ach_retried"] == 1
    ex, dec, st, bal = settle([(1.0, "P1", "BIZ", 500.0, "ACH"), (2.0, "BIZ", "P1", 1000.0, "ACH")], {"P1": 100.0, "BIZ": 5000.0}, {"P1"})
    assert len(ex) == 2 and not dec and bal["P1"] == 600.0               # salary arrives before the retry, payment goes through on day 4


def test_card_pays_partial_when_balance_covers_enough():
    ex, dec, st, _ = settle([(1.0, "P1", "BIZ", 200.0, "card_purchase")], {"P1": 100.0, "BIZ": 0.0}, {"P1"})
    assert ex[0][3] == 90.0 and st["card_purchase_scaled"] == 1
    ex, dec, st, _ = settle([(1.0, "P1", "BIZ", 2000.0, "card_purchase")], {"P1": 100.0, "BIZ": 0.0}, {"P1"})
    assert not ex and dec


def test_deterministic():
    a = settle(*_intents(3))
    b = settle(*_intents(3))
    assert a[0] == b[0] and a[1] == b[1]


def test_metamorphic_infinite_balance_executes_every_intent():
    intents, opening, constrained = _intents(1)
    ex, dec, st, _ = settle(intents, {a: 1e12 for a in opening}, constrained)
    assert not dec and sorted(ex) == sorted(intents)


def test_decline_count_is_monotone_in_opening_balance():
    intents, _, constrained = _intents(2)
    ids = {s for _, s, _, _, _ in intents} | {t for _, _, t, _, _ in intents}
    prev = None
    for scale in (50, 500, 5000, 50000):
        _, dec, _, _ = settle(intents, {a: float(scale) for a in ids}, constrained)
        if prev is not None:
            assert len(dec) <= prev + 2          # small slack: scaled payments change later balances
        prev = len(dec)


def test_closed_form_single_account():
    # balance 100, three DDs of 40 on days 1,2,3: first two paid (balance 20), third returned
    ex, dec, st, bal = settle([(1, "P", "M", 40, "DD"), (2, "P", "M", 40, "DD"), (3, "P", "M", 40, "DD")], {"P": 100.0, "M": 0.0}, {"P"})
    assert len(ex) == 2 and len(dec) == 1 and dec[0]["reason"] == "AM04" and abs(bal["P"] - 20.0) < 1e-9
    # ACH of 150 on a 100 balance with a 60 deposit on day 2: retried day 4, then paid
    ex, dec, st, bal = settle([(1, "P", "M", 150, "ACH"), (2, "P", "P", 60, "cash_deposit")], {"P": 100.0, "M": 0.0}, {"P"})
    assert len(dec) == 0 and any(r[4] == "ACH" and r[0] == 4 for r in ex)


def test_retry_never_lands_past_horizon():
    ex, dec, _, _ = settle([(98, "P", "M", 150, "ACH")], {"P": 100.0, "M": 0.0}, {"P"}, horizon=100)
    assert not ex and dec and dec[0]["reason"] == "missed_payment"
