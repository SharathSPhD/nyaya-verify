"""Exact counts and totals over a case ledger, with the rows used, so a judge or a person need not add them up by hand.

`figure` is the tool; the typed-claims checker uses it for any quantity that names a `window`. A window is "all", "30d"
(the 30 days up to the latest transaction on record) or "2026-01-01..2026-01-31" (both days included). Money is summed
in decimal, to the cent.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal

from ..core.model import check_window

QUANTITIES = ("count", "sum", "max", "avg")
SCOPES = ("in", "out", "all", "cash", "noncash")


def in_window(txns: list[dict], window: str) -> list[dict]:
    check_window(window)
    if window == "all" or not txns:
        return list(txns)
    when = [datetime.fromisoformat(str(x["ts"])) for x in txns]
    if window.endswith("d"):
        end, span = max(when), timedelta(days=int(window[:-1]))
        return [x for x, t in zip(txns, when, strict=True) if end - t <= span]
    first, last = (date.fromisoformat(d) for d in window.split(".."))
    return [x for x, t in zip(txns, when, strict=True) if first <= t.date() <= last]


def scoped(txns: list[dict], subject: str, scope: str) -> list[dict]:
    if scope == "all":
        return list(txns)
    if scope in ("in", "out"):
        mine, other = ("dst_account", "src_account") if scope == "in" else ("src_account", "dst_account")
        return [x for x in txns if x[mine] == subject and x[other] != subject]
    if scope in ("cash", "noncash"):
        return [x for x in txns if str(x["payment_format"]).startswith("cash") == (scope == "cash")]
    raise ValueError(f"scope must be one of {SCOPES}, not {scope!r}")


def figure(txns: list[dict], subject: str, quantity: str, scope: str = "all", window: str = "all") -> dict:
    """{"value": the exact figure (None for max or average of no rows), "rows": the transactions it was computed from}."""
    if quantity not in QUANTITIES:
        raise ValueError(f"quantity must be one of {QUANTITIES}, not {quantity!r}")
    rows = scoped(in_window(txns, window), subject, scope)
    amounts = [Decimal(str(x["amount"])) for x in rows]
    if quantity == "count":
        value = float(len(rows))
    elif quantity == "sum":
        value = float(sum(amounts, Decimal(0)))
    elif not rows:
        value = None
    else:
        value = float(max(amounts)) if quantity == "max" else float(sum(amounts) / len(amounts))
    return {"quantity": quantity, "scope": scope, "window": window, "value": value, "rows": rows}
