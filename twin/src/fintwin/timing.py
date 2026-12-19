"""Event timing with two stylised facts that a homogeneous Poisson process lacks (found by validation/stylised.py):
bursty human activity (Poisson cluster process => heavy-tailed inter-event times, burstiness B > 0) and weekday seasonality.
Mean event rate per month is preserved."""
from __future__ import annotations

import math

WEEKDAY_W = (1.0, 1.0, 1.0, 1.0, 1.0, 0.45, 0.30)       # Mon..Sun relative activity (EPOCH 2026-01-01 is a Thursday)
_MEAN_W = sum(WEEKDAY_W) / 7
EPOCH_DOW = 3
CLUSTER_MEAN = 2.5
CLUSTER_SCALE_DAYS = 0.8


def _poisson(rng, lam: float) -> int:
    if lam <= 0:
        return 0
    if lam > 500:
        return max(0, round(rng.gauss(lam, math.sqrt(lam))))
    L, k, p = math.exp(-lam), 0, 1.0
    while p > L:
        k += 1
        p *= rng.random()
    return k - 1


def event_days(rng, per_month: float, days: int, bursty: bool = True) -> list[float]:
    """Event times (float days in [0, days)) for one agent at `per_month` expected events per 30 days."""
    if per_month <= 0:
        return []
    lam = per_month * days / 30 / _MEAN_W              # pre-thinning rate
    out: list[float] = []
    if bursty:
        for _ in range(_poisson(rng, lam / CLUSTER_MEAN)):
            c = rng.uniform(0, days)
            size = 1 + _poisson(rng, CLUSTER_MEAN - 1)
            for _ in range(size):
                out.append(c + rng.expovariate(1 / CLUSTER_SCALE_DAYS) * rng.choice((-1, 1)) if size > 1 else c)
    else:
        out = [rng.uniform(0, days) for _ in range(_poisson(rng, lam))]
    return sorted(t for t in out if 0 <= t < days and rng.random() < WEEKDAY_W[(int(t) + EPOCH_DOW) % 7])
