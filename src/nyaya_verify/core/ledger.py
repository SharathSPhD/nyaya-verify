"""One shared way to read cash in a ledger.

A cash deposit or withdrawal is ONE record whose source and destination are the same account. A reader that files each
record under both ends lists it twice, and a reader that takes "destination is this account" to mean money came in reads
a withdrawal as a receipt. Use ``by_account`` for per-account histories and ``is_inflow`` / ``is_outflow`` for
direction. tests/test_cash_reader.py fails if a new per-account index files a record under both ends.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Hashable, Iterable
from typing import TypeVar

CASH_DEPOSIT, CASH_WITHDRAWAL = "cash_deposit", "cash_withdrawal"

T = TypeVar("T")


def is_inflow(fmt: str, dst: str, account: str) -> bool:
    """Does this record bring money into ``account``?"""
    return dst == account and fmt != CASH_WITHDRAWAL


def is_outflow(fmt: str, src: str, account: str) -> bool:
    """Does this record take money out of ``account``?"""
    return src == account and fmt != CASH_DEPOSIT


def direction(fmt: str, dst: str, account: str) -> str:
    """``in`` or ``out`` for a record that is already known to belong to ``account``."""
    return "in" if is_inflow(fmt, dst, account) else "out"


def by_account(records: Iterable[T], ends: Callable[[T], tuple[Hashable, Hashable]] | None = None) -> dict:
    """Records per account, each listed once per account. ``ends`` gives (source, destination); the default reads
    ``src_account`` and ``dst_account`` keys."""
    ends = ends or (lambda r: (r["src_account"], r["dst_account"]))
    out: dict = defaultdict(list)
    for r in records:
        src, dst = ends(r)
        out[src].append(r)
        if dst != src:
            out[dst].append(r)
    return out
