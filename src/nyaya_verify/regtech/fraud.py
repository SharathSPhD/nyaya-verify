"""Card / account fraud rules service (software layer): velocity, amount, device, geo, channel.

    fe = FraudEngine(FraudConfig())
    r = fe.score(event, history, card_profile)     # -> FraudResult(rules fired, rule_score, block)
`history` is the customer's prior events (any order). Rules are additive risk weights; a hard-block flag is
set when configured block rules fire. Everything fired is listed by rule id for explainability.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta

# country centroids (lat, lon); same convention as the finsynth connector
CENTROID = {"FR": (46.2, 2.2), "SE": (60.1, 18.6), "GB": (54.0, -2.0), "DE": (51.2, 10.4),
            "ES": (40.4, -3.7), "NL": (52.1, 5.3), "US": (39.8, -98.6), "IN": (20.6, 78.9),
            "KY": (19.3, -81.3), "NG": (9.1, 8.7), "AE": (23.4, 53.8), "SG": (1.35, 103.8),
            "CA": (56.1, -106.3), "JP": (36.2, 138.3), "BR": (-14.2, -51.9), "IT": (41.9, 12.6),
            "TR": (38.9, 35.2), "PA": (8.5, -80.8), "VG": (18.4, -64.6), "TH": (15.9, 100.99)}


def haversine_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    la1, lo1, la2, lo2 = map(math.radians, (*a, *b))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(h))


@dataclass
class Event:
    id: str
    ts: datetime
    card: str
    amount: float
    country: str = ""
    device: str = ""
    channel: str = "pos"                 # pos | cnp | atm
    mcc: str = ""
    geo: tuple[float, float] | None = None

    @classmethod
    def from_dict(cls, d: dict) -> Event:
        ts = d["ts"] if isinstance(d["ts"], datetime) else datetime.fromisoformat(d["ts"])
        g = d.get("geo")
        return cls(str(d["id"]), ts, d["card"], float(d["amount"]), d.get("country", ""), d.get("device", ""),
                   d.get("channel", "pos"), str(d.get("mcc", "")), tuple(g) if g else None)

    def point(self) -> tuple[float, float] | None:
        return self.geo or CENTROID.get(self.country)


@dataclass
class FraudConfig:
    velocity_1h_max: int = 5
    velocity_24h_max: int = 15
    amount_ratio_warn: float = 5.0
    amount_ratio_high: float = 15.0
    impossible_kmh: float = 1000.0
    min_travel_km: float = 300.0
    shared_device_cards: int = 3
    high_risk_mcc: tuple[str, ...] = ("4829", "6051", "7995", "6211")
    high_risk_countries: tuple[str, ...] = ("KY", "VG", "NG", "PA")
    weights: dict[str, float] = field(default_factory=lambda: {
        "velocity_1h": 0.25, "velocity_24h": 0.15, "amount_spike": 0.25, "amount_extreme": 0.15,
        "new_device": 0.20, "new_country": 0.15, "impossible_travel": 0.45, "shared_device_ring": 0.40,
        "high_risk_mcc": 0.10, "high_risk_country": 0.10, "cnp_new_device": 0.15})
    block_rules: tuple[str, ...] = ("impossible_travel", "shared_device_ring")
    block_score: float = 0.8

    @classmethod
    def from_dict(cls, d: dict | None) -> FraudConfig:
        d = dict(d or {})
        base = cls()
        w = {**base.weights, **(d.pop("weights", {}) or {})}
        return cls(weights=w, **{k: (tuple(v) if isinstance(v, list) else v) for k, v in d.items()
                                 if k in cls.__dataclass_fields__ and k != "weights"})


@dataclass
class FraudResult:
    event_id: str
    rules: list[str]
    rule_score: float
    block: bool
    details: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {"event_id": self.event_id, "rules": self.rules, "rule_score": round(self.rule_score, 4),
                "block": self.block, "details": self.details}


class FraudEngine:
    def __init__(self, config: FraudConfig | None = None):
        self.cfg = config or FraudConfig()

    def features(self, ev: Event, history: list[Event], avg_ticket: float | None = None,
                 device_cards: dict[str, set[str]] | None = None) -> dict[str, float]:
        """Numeric behavioural features (shared by rules and the ML tier). No identifiers."""
        prior = sorted((h for h in history if h.ts < ev.ts and h.card == ev.card), key=lambda h: h.ts)
        n1 = sum(1 for h in prior if ev.ts - h.ts <= timedelta(hours=1))
        n24 = sum(1 for h in prior if ev.ts - h.ts <= timedelta(hours=24))
        avg = avg_ticket or (sum(h.amount for h in prior) / len(prior) if prior else 0.0)
        ratio = ev.amount / avg if avg else 0.0
        known_dev = {h.device for h in prior if h.device}
        known_cty = {h.country for h in prior if h.country}
        speed = dist = 0.0
        if prior and ev.point() and prior[-1].point():
            dist = haversine_km(prior[-1].point(), ev.point())
            hrs = max((ev.ts - prior[-1].ts).total_seconds() / 3600, 1 / 60)
            speed = dist / hrs
        cards_on_dev = len((device_cards or {}).get(ev.device, set()) | {ev.card}) if ev.device else 1
        return {
            "velocity_1h": float(n1), "velocity_24h": float(n24), "amount": ev.amount,
            "amount_ratio": ratio, "new_device": float(bool(prior) and ev.device not in known_dev),
            "new_country": float(bool(prior) and ev.country not in known_cty),
            "travel_km": dist, "travel_kmh": speed, "cards_on_device": float(cards_on_dev),
            "cnp": float(ev.channel == "cnp"), "night": float(ev.ts.hour < 5),
            "high_risk_mcc": float(ev.mcc in self.cfg.high_risk_mcc),
            "high_risk_country": float(ev.country in self.cfg.high_risk_countries),
        }

    def score(self, ev: Event, history: list[Event], avg_ticket: float | None = None,
              device_cards: dict[str, set[str]] | None = None) -> FraudResult:
        c, f = self.cfg, self.features(ev, history, avg_ticket, device_cards)
        fired: dict[str, str] = {}
        if f["velocity_1h"] >= c.velocity_1h_max:
            fired["velocity_1h"] = f"{int(f['velocity_1h'])} events in 1h"
        if f["velocity_24h"] >= c.velocity_24h_max:
            fired["velocity_24h"] = f"{int(f['velocity_24h'])} events in 24h"
        if f["amount_ratio"] >= c.amount_ratio_warn:
            fired["amount_spike"] = f"{f['amount_ratio']:.1f}x customer average"
        if f["amount_ratio"] >= c.amount_ratio_high:
            fired["amount_extreme"] = f"{f['amount_ratio']:.1f}x customer average"
        if f["new_device"]:
            fired["new_device"] = ev.device
            if f["cnp"]:
                fired["cnp_new_device"] = "card-not-present on a new device"
        if f["new_country"]:
            fired["new_country"] = ev.country
        if f["travel_kmh"] >= c.impossible_kmh and f["travel_km"] >= c.min_travel_km:
            fired["impossible_travel"] = f"{f['travel_km']:.0f} km at {f['travel_kmh']:.0f} km/h"
        if f["cards_on_device"] >= c.shared_device_cards:
            fired["shared_device_ring"] = f"{int(f['cards_on_device'])} cards on device {ev.device}"
        if f["high_risk_mcc"]:
            fired["high_risk_mcc"] = ev.mcc
        if f["high_risk_country"]:
            fired["high_risk_country"] = ev.country
        score = min(1.0, sum(c.weights.get(r, 0.0) for r in fired))
        block = any(r in fired for r in c.block_rules) or score >= c.block_score
        return FraudResult(ev.id, sorted(fired), score, block, fired)
