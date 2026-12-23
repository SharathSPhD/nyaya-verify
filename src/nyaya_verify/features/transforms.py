"""Registered feature transforms. Each is f(subject, counterpart, params, t) -> value.

`subject` and `counterpart` are raw attribute dicts. Transforms are pure and deterministic.
"""
from __future__ import annotations

import math
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from ..core import context_facts
from ..core.identity import (  # noqa: F401  (re-exported)
    _date,
    alias_evidence,
    attr_equal,
    comparable_name,
    dob_exact,
    dob_far_apart,
    id_number_conflict,
    id_number_other,
    nationality_equal,
    dob_gap_years,
    dob_conflict,
    dob_unconfirmed_same_year,
    jaro_winkler,
    name_similarity,
    normalise_name,
)

Transform = Callable[[dict, dict | None, dict, datetime], Any]
_T: dict[str, Transform] = {}


def transform(name: str):
    def deco(fn):
        _T[name] = fn
        return fn
    return deco


def get_transform(name: str) -> Transform:
    if name not in _T:
        raise KeyError(f"unknown transform {name!r}")
    return _T[name]


def registered_transforms() -> list[str]:
    return sorted(_T)


def _window(txs, t, days, types=None):
    lo = t - timedelta(days=days)
    return [x for x in txs if lo <= _date(x["ts"]) <= t and (types is None or x["type"] in types)]


LEDGER_TYPES = {"cash_in", "cash_out", "wire_in", "wire_out"}   # the documented record types (docs/INTEGRATE.md)


def _ledger(s, t, days):
    """The account's records in the period, or None if one has a type we do not know: its money would be read as
    absent, so there is no fact."""
    txs = _window(s.get("transactions", []), t, days)
    return None if any(x.get("type") not in LEDGER_TYPES for x in txs) else txs


# ---------- identity / screening ----------
# the comparisons live in core/identity.py, so that the verifier can recompute them
transform("name_similarity")(name_similarity)
transform("dob_gap_years")(dob_gap_years)
transform("dob_exact")(dob_exact)
transform("dob_unconfirmed_same_year")(dob_unconfirmed_same_year)
transform("dob_conflict")(dob_conflict)
transform("dob_far_apart")(dob_far_apart)
transform("id_number_other")(id_number_other)
transform("id_number_conflict")(id_number_conflict)
transform("nationality_equal")(nationality_equal)
transform("attr_equal")(attr_equal)
transform("alias_evidence")(alias_evidence)


# ---------- reference lists (shabda) ----------
@transform("in_list")
def in_list(s, c, p, t):
    return s.get(p["attr"]) in set(p["values"])


def _yes(value) -> bool:
    """A yes/no field: true, false, 1 or 0. Anything else is not read, because `bool("false")` is True."""
    if value is None:
        return False
    if isinstance(value, (bool, int, float)) and value in (0, 1):
        return bool(value)
    raise ValueError(f"expected true or false, got {value!r}"[:80])


@transform("count_positive")
def count_positive(s, c, p, t):
    listed = s.get(p["attr"]) or []
    if not isinstance(listed, (list, tuple)):
        raise ValueError("expected a list")
    return len(listed) > 0


@transform("flag")
def flag(s, c, p, t):
    return _yes(s.get(p["attr"]))


# ---------- account / transactions ----------
@transform("days_since")
def days_since(s, c, p, t):
    return (t - _date(s[p["attr"]])).days


@transform("near_threshold_count")
def near_threshold_count(s, c, p, t):
    th, band = p["threshold"], p.get("band", 0.1)
    txs = _ledger(s, t, p["days"])
    if txs is None:
        return None
    return sum(1 for x in txs if x["type"] in p["types"] and th * (1 - band) <= x["amount"] < th)


@transform("pass_through_ratio")
def pass_through_ratio(s, c, p, t):
    txs = _ledger(s, t, p["days"])
    if txs is None:
        return None
    inflow = sum(x["amount"] for x in txs if x["type"] in p["in_types"])
    outflow = sum(x["amount"] for x in txs if x["type"] in p["out_types"])
    if not inflow:
        return None if outflow else 0.0       # money left and none came in: there is no ratio, not a low one
    return round(outflow / inflow, 4)


@transform("distinct_counterparties")
def distinct_counterparties(s, c, p, t):
    txs = _ledger(s, t, p["days"])
    if txs is None:
        return None
    return len({x["counterparty"] for x in txs if x["type"] in p["types"]})


@transform("activity_matches_profile")
def activity_matches_profile(s, c, p, t):
    txs = _ledger(s, t, p["days"])
    if txs is None:
        return None
    moved = max(sum(x["amount"] for x in txs if x["type"] in p[k]) for k in ("in_types", "out_types"))
    return moved <= s.get("declared_monthly_income", 0) * p.get("factor", 1.5)


# ---------- optional AML context blocks ----------
# the definitions live in core/context_facts.py, so that the verifier can recompute them
@transform("context_fact")
def context_fact(s, c, p, t):
    return context_facts.compute(p["fact"], s, t, p["subject"])


# ---------- payment / session events (fraud) ----------
@transform("event_flag")
def event_flag(s, c, p, t):
    return _yes(s.get("event", {}).get(p["attr"]))


@transform("event_value")
def event_value(s, c, p, t):
    return float(s.get("event", {}).get(p["attr"], 0) or 0)


@transform("new_device")
def new_device(s, c, p, t):
    return s["event"]["device_id"] not in set(s.get("known_devices", []))


@transform("payee_new")
def payee_new(s, c, p, t):
    return s["event"]["payee"] not in set(s.get("known_payees", []))


@transform("amount_vs_avg_ratio")
def amount_vs_avg_ratio(s, c, p, t):
    avg = s.get("avg_payment")
    if not avg:
        return None                           # no history of payments: there is nothing to compare with
    return round(s["event"]["amount"] / avg, 3)


def _haversine(a, b):
    r = 6371.0
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


@transform("geo_velocity_kmh")
def geo_velocity_kmh(s, c, p, t):
    last, ev = s.get("last_login"), s["event"]
    if not last:
        return None                           # no earlier login on record: no speed, not a slow one
    hours = max((_date(ev["ts"]) - _date(last["ts"])).total_seconds() / 3600, 1e-3)
    return round(_haversine(last["geo"], ev["geo"]) / hours, 1)


@transform("password_reset_within")
def password_reset_within(s, c, p, t):
    pr = s.get("last_password_reset")
    return bool(pr) and (_date(s["event"]["ts"]) - _date(pr)) <= timedelta(hours=p["hours"])
