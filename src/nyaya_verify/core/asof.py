"""Nothing from after the decision. One rule, used by every generator consumer and desk path.

A case has an alert date (when monitoring raised it) and a decision date (`Case.decision_time`, set by the process and never
by a label). Every record and paper says when it became available. Nothing available after the decision date is read.
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from datetime import date, datetime

AVAILABLE_KEYS = ("available_on", "ts", "replied_on")       # in this order; a paper's `issued` is NOT when it arrived
_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?)?$")


def is_after(value: str, decision: datetime) -> bool:
    """A date without a time is after only when its day is after the decision's day."""
    return date.fromisoformat(value) > decision.date() if len(value) == 10 else datetime.fromisoformat(value) > decision


def available_on(item: dict) -> str | None:
    return next((str(item[k]) for k in AVAILABLE_KEYS if item.get(k)), None)


def visible(items: Iterable[dict], decision: datetime) -> list[dict]:
    """The records that had arrived by the decision. A record with no date is an error, not a free pass."""
    out = []
    for item in items:
        when = available_on(item)
        if when is None:
            raise ValueError(f"record with none of {AVAILABLE_KEYS}: {sorted(item)}")
        if not is_after(when, decision):
            out.append(item)
    return out


def late_dates(obj, decision: datetime, path: str = "") -> Iterator[tuple[str, str]]:
    """Every (path, date) anywhere in a JSON-like object that lies after the decision."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from late_dates(v, decision, f"{path}.{k}" if path else str(k))
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            yield from late_dates(v, decision, path)
    elif isinstance(obj, str) and _ISO.match(obj) and is_after(obj, decision):
        yield path, obj
