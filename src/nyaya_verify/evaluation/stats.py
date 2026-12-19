"""Statistics (REQ-E2). Standard library only, so results are easy to audit."""
from __future__ import annotations

import math
import random
from statistics import NormalDist


def _z(conf: float) -> float:
    return NormalDist().inv_cdf(1 - (1 - conf) / 2)


def wilson(k: int, n: int, conf: float = 0.95) -> tuple[float, float]:
    if n == 0:
        return 0.0, 1.0
    z, p = _z(conf), k / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return max(0.0, c - h), min(1.0, c + h)


def mcnemar_exact(b: int, c: int) -> float:
    """Two-sided exact McNemar p-value from discordant counts b and c."""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def n_for_halfwidth(p: float, h: float, conf: float = 0.95) -> int:
    """Smallest n whose Wilson interval half-width at proportion p is <= h."""
    n = 10
    while True:
        lo, hi = wilson(round(p * n), n, conf)
        if (hi - lo) / 2 <= h:
            return n
        n += 5


def bootstrap_diff_ci(a: list[int], b: list[int], resamples: int = 2000, conf: float = 0.95,
                      seed: int = 0) -> tuple[float, float]:
    """Percentile CI for mean(a) - mean(b), paired by index."""
    rng = random.Random(seed)
    n = len(a)
    diffs = []
    for _ in range(resamples):
        idx = [rng.randrange(n) for _ in range(n)]
        diffs.append(sum(a[i] for i in idx) / n - sum(b[i] for i in idx) / n)
    diffs.sort()
    lo = diffs[int((1 - conf) / 2 * resamples)]
    hi = diffs[min(resamples - 1, int((1 + conf) / 2 * resamples))]
    return lo, hi


def cluster_bootstrap_mean(values: list[int], clusters: list[str], resamples: int = 2000,
                           conf: float = 0.95, seed: int = 0) -> tuple[float, float]:
    """Percentile CI for a proportion when items are grouped (worlds, scenario templates).

    Whole clusters are resampled, so items sharing a world are not counted as independent.
    """
    rng = random.Random(seed)
    groups: dict[str, list[int]] = {}
    for v, c in zip(values, clusters):
        groups.setdefault(c, []).append(v)
    keys = list(groups)
    stats = []
    for _ in range(resamples):
        k, n = 0, 0
        for c in (rng.choice(keys) for _ in keys):
            k += sum(groups[c]); n += len(groups[c])
        stats.append(k / n)
    stats.sort()
    return stats[int((1 - conf) / 2 * resamples)], stats[min(resamples - 1, int((1 + conf) / 2 * resamples))]


def cluster_wilson(values: list[int], clusters: list[str], conf: float = 0.95) -> dict:
    """Conservative interval at the cluster level: a cluster 'succeeds' only if every item in it
    does. With few clusters (scenario templates) this is the honest sample size.
    """
    groups: dict[str, list[int]] = {}
    for v, c in zip(values, clusters):
        groups.setdefault(c, []).append(v)
    k = sum(all(g) for g in groups.values())
    lo, hi = wilson(k, len(groups), conf)
    return {"clusters": len(groups), "clusters_all_hit": k, "lo": round(lo, 4), "hi": round(hi, 4)}
