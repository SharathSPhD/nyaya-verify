"""Balance-constrained execution of lawful flows (ODD section "Balances and behavioural response").

Agents propose payments (intents); this settles them in time order against account balances, and a person's behaviour responds to a shortfall:
  - direct debit with insufficient funds: not paid, the creditor's debit is RETURNED (reason AM04), recorded in `declines`;
  - other bank transfers (ACH): the person retries once three days later, then misses the payment;
  - wires, card purchases, cash withdrawals: the person pays a smaller amount (90% of the balance) if that is at least 20% of the intended amount, otherwise the payment is declined;
  - deposits and incoming payments always credit.
Only PERSON accounts are constrained. Businesses and shells are funded by revenue and credit lines that are not modelled, and illicit proceeds enter the system from outside (placement), so crime
flows are not constrained. The same function settles the custom engine and the Mesa model, so the constraint is shared code; its correctness is tested as properties in tests/test_settlement.py
(no constrained account ever negative, balance conservation, determinism), not by docking."""
from __future__ import annotations

import heapq
from collections import Counter

OPENING_MONTHS = 3.0
OPENING_FLOOR = 500.0
RETRY_DAYS = 3.0
SCALE_FRACTION = 0.9
MIN_SCALE = 0.2


def opening_balance(monthly_income: float) -> float:
    return max(OPENING_FLOOR, OPENING_MONTHS * monthly_income)


def settle(intents, opening: dict[str, float], constrained: set[str], horizon: float | None = None):
    """intents: iterable of (day, src, dst, amount, fmt). Returns (executed, declines, stats, balances); executed rows are (day, src, dst, amount, fmt) in time order."""
    bal = dict(opening)
    heap = [(d, i, 0, s, t, a, f) for i, (d, s, t, a, f) in enumerate(intents)]
    heapq.heapify(heap)
    seq = len(heap)
    executed, declines, stats = [], [], Counter()
    while heap:
        d, i, retried, s, t, a, f = heapq.heappop(heap)
        if f == "cash_deposit":
            bal[s] = bal.get(s, 0.0) + a
            executed.append((d, s, t, a, f))
            continue
        if s not in constrained:
            bal[s] = bal.get(s, 0.0) - a
            bal[t] = bal.get(t, 0.0) + (a if f != "cash_withdrawal" else 0.0)
            executed.append((d, s, t, a, f))
            continue
        have = bal.get(s, 0.0)
        if have >= a:
            pay = a
        elif f == "DD":
            declines.append({"day": d, "debtor": s, "creditor": t, "amount": a, "fmt": f, "reason": "AM04"})
            stats["dd_returned"] += 1
            continue
        elif f == "ACH":
            if not retried and (horizon is None or d + RETRY_DAYS < horizon):          # a retry past the last simulated day would spill out of the horizon
                seq += 1
                heapq.heappush(heap, (d + RETRY_DAYS, seq, 1, s, t, a, f))
                stats["ach_retried"] += 1
            else:
                declines.append({"day": d, "debtor": s, "creditor": t, "amount": a, "fmt": f, "reason": "missed_payment"})
                stats["ach_missed"] += 1
            continue
        else:
            part = SCALE_FRACTION * have
            if part >= MIN_SCALE * a:
                pay = round(part, 2)
                stats[f"{f}_scaled"] += 1
            else:
                declines.append({"day": d, "debtor": s, "creditor": t, "amount": a, "fmt": f, "reason": "declined_insufficient_funds"})
                stats[f"{f}_declined"] += 1
                continue
        bal[s] = have - pay
        if f != "cash_withdrawal":
            bal[t] = bal.get(t, 0.0) + pay
        executed.append((d, s, t, pay, f))
    stats["executed"] = len(executed)
    stats["declined_total"] = len(declines)
    return executed, declines, dict(stats), bal
