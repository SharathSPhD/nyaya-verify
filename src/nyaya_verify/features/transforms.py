"""Registered feature transforms. Each is f(subject, counterpart, params, t) -> value.

`subject` and `counterpart` are raw attribute dicts. Transforms are pure and deterministic.
"""
from __future__ import annotations

import math
import re
import unicodedata
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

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


# ---------- string similarity ----------
def jaro_winkler(a: str, b: str, p: float = 0.1) -> float:
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    md = max(len(a), len(b)) // 2 - 1
    am, bm = [False] * len(a), [False] * len(b)
    m = 0
    for i, ca in enumerate(a):
        for j in range(max(0, i - md), min(i + md + 1, len(b))):
            if not bm[j] and b[j] == ca:
                am[i] = bm[j] = True
                m += 1
                break
    if m == 0:
        return 0.0
    k = t = 0
    for i in range(len(a)):
        if am[i]:
            while not bm[k]:
                k += 1
            if a[i] != b[k]:
                t += 1
            k += 1
    jaro = (m / len(a) + m / len(b) + (m - t / 2) / m) / 3
    pref = 0
    for ca, cb in zip(a[:4], b[:4]):
        if ca != cb:
            break
        pref += 1
    return jaro + pref * p * (1 - jaro)


_HONORIFICS = {"mr", "mrs", "ms", "dr", "sheikh", "haji", "hajji", "prof", "sir", "mme", "mlle"}
_FOLD = str.maketrans({"ı": "i", "İ": "I", "ş": "s", "Ş": "S", "ğ": "g", "Ğ": "G", "ø": "o",
                       "æ": "ae", "ß": "ss", "đ": "d"})


def normalise_name(name: str) -> str:
    s = name.translate(_FOLD)
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    if "," in s:
        last, _, first = s.partition(",")
        s = f"{first} {last}"
    toks = [t for t in re.split(r"[^a-z]+", s) if t and t not in _HONORIFICS]
    return " ".join(sorted(toks))


def _date(v) -> datetime:
    return v if isinstance(v, datetime) else datetime.fromisoformat(str(v))


def _window(txs, t, days, types=None):
    lo = t - timedelta(days=days)
    return [x for x in txs if lo <= _date(x["ts"]) <= t and (types is None or x["type"] in types)]


# ---------- identity / screening ----------
@transform("name_similarity")
def name_similarity(s, c, p, t):
    return round(jaro_winkler(normalise_name(s["name"]), normalise_name(c["name"])), 4)


@transform("dob_gap_years")
def dob_gap_years(s, c, p, t):
    if not s.get("dob") or not c.get("dob"):
        return None
    return abs(_date(s["dob"]).year - _date(c["dob"]).year)


@transform("attr_equal")
def attr_equal(s, c, p, t):
    a, b = s.get(p["attr"]), (c or {}).get(p["attr"])
    if a is None or b is None:
        return None if p.get("none_if_missing") else False
    return str(a).strip().upper() == str(b).strip().upper()


@transform("alias_evidence")
def alias_evidence(s, c, p, t):
    n = normalise_name(s["name"])
    return any(jaro_winkler(n, normalise_name(a)) >= p.get("threshold", 0.95)
               for a in (c or {}).get("aliases", []))


# ---------- reference lists (shabda) ----------
@transform("in_list")
def in_list(s, c, p, t):
    return s.get(p["attr"]) in set(p["values"])


@transform("count_positive")
def count_positive(s, c, p, t):
    return len(s.get(p["attr"], []) or []) > 0


@transform("flag")
def flag(s, c, p, t):
    return bool(s.get(p["attr"], False))


# ---------- account / transactions ----------
@transform("days_since")
def days_since(s, c, p, t):
    return (t - _date(s[p["attr"]])).days


@transform("near_threshold_count")
def near_threshold_count(s, c, p, t):
    th, band = p["threshold"], p.get("band", 0.1)
    txs = _window(s.get("transactions", []), t, p["days"], set(p["types"]))
    return sum(1 for x in txs if th * (1 - band) <= x["amount"] < th)


@transform("pass_through_ratio")
def pass_through_ratio(s, c, p, t):
    txs = _window(s.get("transactions", []), t, p["days"])
    inflow = sum(x["amount"] for x in txs if x["type"] in p["in_types"])
    outflow = sum(x["amount"] for x in txs if x["type"] in p["out_types"])
    return round(outflow / inflow, 4) if inflow else 0.0


@transform("distinct_counterparties")
def distinct_counterparties(s, c, p, t):
    txs = _window(s.get("transactions", []), t, p["days"], set(p["types"]))
    return len({x["counterparty"] for x in txs})


@transform("activity_matches_profile")
def activity_matches_profile(s, c, p, t):
    txs = _window(s.get("transactions", []), t, p["days"], set(p["in_types"]))
    inflow = sum(x["amount"] for x in txs)
    return inflow <= s.get("declared_monthly_income", 0) * p.get("factor", 1.5)


# ---------- payment / session events (fraud) ----------
@transform("event_flag")
def event_flag(s, c, p, t):
    return bool(s.get("event", {}).get(p["attr"], False))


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
    avg = s.get("avg_payment", 0) or 1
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
        return 0.0
    hours = max((_date(ev["ts"]) - _date(last["ts"])).total_seconds() / 3600, 1e-3)
    return round(_haversine(last["geo"], ev["geo"]) / hours, 1)


@transform("password_reset_within")
def password_reset_within(s, c, p, t):
    pr = s.get("last_password_reset")
    return bool(pr) and (_date(s["event"]["ts"]) - _date(pr)) <= timedelta(hours=p["hours"])
