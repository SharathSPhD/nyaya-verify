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
