"""Shared helpers: synthetic identities, time, config. No real person or institution is modelled."""
from __future__ import annotations

import math
import random
from datetime import datetime, timedelta

EPOCH = datetime(2026, 1, 1)

_ONSET = ["b", "br", "d", "dr", "f", "g", "gh", "h", "j", "k", "kh", "l", "m", "n", "p", "r", "s", "sh", "t", "tr", "v", "z"]
_VOW = ["a", "e", "i", "o", "u", "ai", "ou", "ia"]
_CODA = ["", "", "n", "r", "l", "s", "k", "m", "d", "v"]

# ISO 3166 codes used as plain attributes; tiers are config, not a statement about any country.
COUNTRIES = {"A": ["DE", "FR", "NL", "SE", "CA", "AU", "JP", "CH"],
             "B": ["BR", "IN", "MX", "TR", "ZA", "TH", "PL"],
             "C": ["PA", "AE", "CY", "MT", "SC", "VG", "KY"]}
CURRENCY = "EUR"


def syllable(rng: random.Random) -> str:
    return rng.choice(_ONSET) + rng.choice(_VOW) + rng.choice(_CODA)


def word(rng: random.Random, n: int | None = None) -> str:
    n = n or rng.choice([2, 2, 3])
    return "".join(syllable(rng) for _ in range(n)).capitalize()


def person_name(rng: random.Random) -> tuple[str, str]:
    return word(rng), word(rng)


def company_name(rng: random.Random) -> str:
    return f"{word(rng)} {rng.choice(['Trading', 'Holdings', 'Logistics', 'Consulting', 'Foods', 'Supplies', 'Partners'])} {rng.choice(['Ltd', 'GmbH', 'BV', 'SA', 'LLC'])}"


def dob(rng: random.Random) -> str:
    return (datetime(1950, 1, 1) + timedelta(days=rng.randint(0, 365 * 50))).strftime("%Y-%m-%d")


def lognormal(rng: random.Random, median: float, sigma: float) -> float:
    return round(math.exp(rng.gauss(math.log(median), sigma)), 2)


def ts(day: float) -> str:
    return (EPOCH + timedelta(days=day)).strftime("%Y-%m-%dT%H:%M:%S")


def rand_time(rng: random.Random, day: int, business: bool = True) -> float:
    h = rng.uniform(8, 18) if business else rng.uniform(0, 24)
    return day + h / 24.0


_W: dict[str, list[float]] = {}


def _weights(tier: str) -> list[float]:
    """sqrt(population) weights from calibration/countries.json (GeoNames, CC BY 4.0); falls back to uniform."""
    if tier not in _W:
        import json
        from pathlib import Path
        p = Path(__file__).resolve().parent / "data" / "countries.json"
        try:
            c = json.loads(p.read_text())["countries"]
            _W[tier] = [c[k]["population"] ** 0.5 for k in COUNTRIES[tier]]
        except (OSError, KeyError):
            _W[tier] = [1.0] * len(COUNTRIES[tier])
    return _W[tier]


def tier_country(rng: random.Random, tier: str) -> str:
    return rng.choices(COUNTRIES[tier], _weights(tier))[0]


# Synthetic-only identifiers: reserved/invalid ranges so nothing can collide with a real person or account.
def fake_iban(n: int) -> str:
    return f"XX00SYNT{n:012d}"          # "XX" is user-assigned in ISO 3166; check digits 00 are invalid


def fake_email(first: str, last: str, n: int) -> str:
    return f"{first.lower()}.{last.lower()}{n}@example.invalid"   # RFC 2606 / 6761 reserved


def fake_phone(n: int) -> str:
    return f"+1-555-01{n % 100:02d}"    # 555-01xx fictional range
