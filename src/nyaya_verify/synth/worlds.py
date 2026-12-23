"""Per-domain world generators (REQ-S1). Raw entities -> feature store -> typed evidence.

Worlds are registered by name so new domains plug in without touching the core (REQ-P3).
"""
from __future__ import annotations

import random
from collections.abc import Callable
from datetime import datetime, timedelta

from ..core.model import Case, Entity, SearchRecord
from ..features.store import FeatureStore
from . import names as N

WorldFn = Callable[[random.Random, str, FeatureStore, datetime, dict], Case]
_WORLDS: dict[str, WorldFn] = {}


def world(name: str):
    def deco(fn):
        _WORLDS[name] = fn
        return fn
    return deco


def get_world(name: str) -> WorldFn:
    return _WORLDS[name]


def registered_worlds() -> list[str]:
    return sorted(_WORLDS)


def _iso(d: datetime) -> str:
    return d.date().isoformat()


def _search(sid, piy, subj, sources, t, days, variants) -> SearchRecord:
    return SearchRecord(id=sid, pratiyogin=piy, subject=subj, sources=list(sources),
                        variants_checked=variants, window_from=t - timedelta(days=days), window_to=t)


def _risk(rng, p_high):
    return "high" if rng.random() < p_high else "standard"


# ------------------------------------------------------------------ screening
@world("screening")
def screening_world(rng: random.Random, cid: str, fs: FeatureStore, t: datetime, cfg: dict) -> Case:
    scen = rng.choices(list(cfg["scenarios"]), weights=list(cfg["scenarios"].values()))[0]
    gi, fi = N.base_name(rng)
    list_name = N.render(gi, fi, rng, variant=False)
    ly = rng.randint(1950, 1995)
    listed = {"name": list_name, "dob": f"{ly}-0{rng.randint(1, 9)}-1{rng.randint(0, 9)}",
              "nationality": rng.choice(N.COUNTRIES), "aliases": []}
    cust = {"name": N.render(gi, fi, rng, variant=True), "dob": None,
            "nationality": rng.choice(N.COUNTRIES), "media_hits": [], "other_list_hits": []}
    gap = rng.randint(0, 1)
    if scen == "id_match":
        listed["id_number"] = cust["id_number"] = f"P{rng.randint(10**6, 10**7)}"
        listed["id_type"] = cust["id_type"] = "passport"
        gap = rng.randint(0, 6)
    elif scen == "name_dob_match":
        if rng.random() < 0.3:
            cust["name"] = N.typo(cust["name"], rng)
    elif scen == "alias_match":
        alias = N.unrelated(gi, fi, rng)
        listed["aliases"] = [alias]
        cust["name"] = alias
    elif scen == "dob_nonmatch":
        gap = rng.randint(3, 40)      # a clear needs dates far apart (20 years or more), as the default pack does
    elif scen == "weak_name":
        cust["name"] = N.unrelated(gi, fi, rng)
        gap = rng.randint(0, 20)
    elif scen == "id_mismatch":
        listed["id_number"] = f"P{rng.randint(10**6, 10**7)}"
        cust["id_number"] = f"P{rng.randint(10**6, 10**7)}"
        listed["id_type"] = cust["id_type"] = "national_id"      # a passport number changes on renewal
        gap = rng.randint(0, 20)
    cust["dob"] = f"{ly + gap * rng.choice([-1, 1])}-0{rng.randint(1, 9)}-0{rng.randint(1, 9)}"
    # A genuine match records the listed date of birth, as the default pack requires; `exact_dates: false` gives one merely
    # within a year (the worlds used before 2026-12-22). Applied after every draw, so both kinds share everything else.
    if scen in ("name_dob_match", "alias_match") and cfg.get("exact_dates", True):
        cust["dob"] = listed["dob"]
    if rng.random() < cfg.get("p_same_nationality", 0.4):
        cust["nationality"] = listed["nationality"]
    C, L = Entity(id="C", kind="customer", attributes=cust), Entity(id="L", kind="list_entry",
                                                                     attributes=listed)
    obs = t - timedelta(days=rng.randint(1, 20))
    ev = fs.materialise(["name_similarity", "dob_gap_years", "dob_exact", "dob_unconfirmed_same_year", "dob_conflict", "dob_far_apart", "id_number_other", "id_number_conflict", "id_number_match", "nationality_match",
                         "alias_evidence"], subject=C, counterpart=L, t=t, observed_at=obs)
    ev += fs.materialise(["adverse_media", "other_list_hits"], subject=C, t=t, observed_at=obs)
    searches = [
        _search("S-OL", "other_list_hits", "C", ["UN", "OFAC", "UK_HMT", "EU"], t, 0,
                rng.randint(3, 6)),
        _search("S-AM", "adverse_media", "C", ["news_api", "gov_db"], t, rng.randint(365, 720),
                rng.randint(2, 5)),
    ]
    return Case(id=cid, domain="screening", decision_time=t, entities=[C, L], evidence=ev,
                searches=searches, risk_tier=_risk(rng, cfg.get("p_high_risk", 0.2)),
                meta={"subject": "C", "predicate": "identity", "scenario": scen})


# ------------------------------------------------------------------ AML
@world("aml")
def aml_world(rng: random.Random, cid: str, fs: FeatureStore, t: datetime, cfg: dict) -> Case:
    scen = rng.choices(list(cfg["scenarios"]), weights=list(cfg["scenarios"].values()))[0]
    age = rng.randint(200, 3000)
    income = rng.choice([2500, 4000, 6000, 9000])
    txs, sof = [], False

    def tx(days_ago, amount, typ, cp):
        txs.append({"ts": _iso(t - timedelta(days=days_ago)), "amount": amount, "type": typ,
                    "counterparty": cp})
    for _ in range(rng.randint(1, 3)):                      # background salary-like inflow
        tx(rng.randint(1, 29), round(income * rng.uniform(0.3, 0.6)), "wire_in", "employer")
    if scen == "structuring":
        for i in range(rng.randint(3, 7)):
            tx(rng.randint(1, 28), rng.randint(9050, 9990), "cash_in", "self")
    elif scen == "pass_through":
        age = rng.randint(20, 170)
        txs.clear()
        amt = rng.randint(20_000, 200_000)
        tx(rng.randint(5, 25), amt, "wire_in", f"co{rng.randint(1, 99)}")
        tx(rng.randint(1, 4), round(amt * rng.uniform(0.92, 0.99)), "wire_out", "offshore")
    elif scen == "fan_in":
        age = rng.randint(10, 85)
        for i in range(rng.randint(10, 25)):
            tx(rng.randint(0, 6), rng.randint(200, 1500), "wire_in", f"p{i}")
    elif scen == "profile_ok":
        tx(rng.randint(1, 20), round(income * 0.2), "wire_out", "landlord")
    elif scen == "sof_documented":
        sof = True
        tx(rng.randint(1, 20), round(income * 0.3), "cash_in", "self")
    acct = {"opened": _iso(t - timedelta(days=age)), "country": rng.choice(
        ["GB", "DE", "FR", "PA", "AE", "IR", "TR", "ES"]), "declared_monthly_income": income,
        "transactions": txs, "sof_documented": sof, "media_hits": [], "prior_sars": []}
    A = Entity(id="A", kind="account", attributes=acct)
    obs = t - timedelta(hours=rng.randint(1, 48))
    ev = fs.materialise(["cash_near_threshold_30d", "pass_through_ratio", "distinct_senders_7d",
                         "account_age_days", "activity_matches_profile",
                         "documented_source_of_funds", "high_risk_jurisdiction", "adverse_media",
                         "prior_sar"], subject=A, t=t, observed_at=obs)
    searches = [_search("S-AM", "adverse_media", "A", ["news_api", "gov_db"], t,
                        rng.randint(365, 720), rng.randint(2, 4)),
                _search("S-PS", "prior_sar", "A", ["case_mgmt"], t, rng.randint(1825, 2500), 1)]
    return Case(id=cid, domain="aml", decision_time=t, entities=[A], evidence=ev,
                searches=searches, risk_tier=_risk(rng, cfg.get("p_high_risk", 0.2)),
                meta={"subject": "A", "predicate": "suspicion", "scenario": scen})


# ------------------------------------------------------------------ fraud
CITIES = {"London": (51.5, -0.12), "Singapore": (1.35, 103.8), "New York": (40.7, -74.0),
          "Lagos": (6.5, 3.4), "Manchester": (53.5, -2.24), "Dubai": (25.2, 55.3)}


@world("fraud")
def fraud_world(rng: random.Random, cid: str, fs: FeatureStore, t: datetime, cfg: dict) -> Case:
    scen = rng.choices(list(cfg["scenarios"]), weights=list(cfg["scenarios"].values()))[0]
    home = rng.choice(["London", "Manchester"])
    ev_ts = t - timedelta(minutes=rng.randint(5, 300))
    devices, payees = [f"d{i}" for i in range(rng.randint(1, 3))], [f"y{i}" for i in range(3)]
    avg = rng.choice([80, 150, 400, 900])
    event = {"ts": ev_ts.isoformat(), "device_id": devices[0], "payee": payees[0],
             "amount": round(avg * rng.uniform(0.5, 2.0), 2), "geo": CITIES[home],
             "customer_confirmed": False, "three_ds_passed": True}
    last_login = {"ts": (ev_ts - timedelta(hours=rng.randint(6, 72))).isoformat(),
                  "geo": CITIES[rng.choice(["London", "Manchester"])]}
    reset = None
    if scen == "ato":
        event.update(device_id="dX", payee="yNEW", three_ds_passed=rng.random() < 0.5,
                     amount=round(avg * rng.uniform(3, 12), 2))
        reset = (ev_ts - timedelta(hours=rng.randint(1, 20))).isoformat()
    elif scen == "impossible_travel":
        far = rng.choice(["Singapore", "New York", "Lagos", "Dubai"])
        event.update(geo=CITIES[far], three_ds_passed=False)
        last_login = {"ts": (ev_ts - timedelta(minutes=rng.randint(30, 180))).isoformat(),
                      "geo": CITIES[home]}
    elif scen == "known_genuine":
        pass
    elif scen == "confirmed_genuine":
        event.update(device_id="dX", payee="yNEW", customer_confirmed=True,
                     amount=round(avg * rng.uniform(2, 8), 2))
    acct = {"opened": _iso(t - timedelta(days=rng.randint(100, 4000))),
            "country": rng.choice(["GB", "GB", "GB", "PA"]), "known_devices": devices,
            "known_payees": payees, "avg_payment": avg, "event": event,
            "last_login": last_login, "last_password_reset": reset, "media_hits": []}
    A = Entity(id="A", kind="account", attributes=acct)
    obs = t - timedelta(minutes=rng.randint(1, 4))
    ev = fs.materialise(["new_device", "payee_new", "amount_vs_avg_ratio", "geo_velocity_kmh",
                         "password_reset_24h", "customer_confirmed", "three_ds_passed",
                         "high_risk_jurisdiction", "account_age_days", "adverse_media"],
                        subject=A, t=t, observed_at=obs)
    searches = [_search("S-AM", "adverse_media", "A", ["news_api"], t, rng.randint(365, 500), 1)]
    return Case(id=cid, domain="fraud", decision_time=t, entities=[A], evidence=ev,
                searches=searches, risk_tier=_risk(rng, cfg.get("p_high_risk", 0.2)),
                meta={"subject": "A", "predicate": "payment", "scenario": scen})
