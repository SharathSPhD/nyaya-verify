"""ML tier (stdlib only, deterministic): logistic regression, gradient-boosted stumps, robust anomaly.

Backends are small on purpose so the platform has no heavy dependency and results are reproducible. For
large runs (Spark) train with LightGBM/XGBoost/scikit-learn externally and load through `ExternalModel`
(any object with `predict_proba(row) -> float`), keeping the same `MLTier` interface.

    tier = MLTier.train(rows, labels, kind="gbt")      # rows: list[dict[str,float]]
    p = tier.score(row)                                # probability-like in [0,1]
    tier.save("m.json"); MLTier.load("m.json")
"""
from __future__ import annotations

import itertools
import json
import math
import random
import statistics
from dataclasses import dataclass, field
from pathlib import Path


def _sig(z: float) -> float:
    return 1 / (1 + math.exp(-max(-30.0, min(30.0, z))))


def auc(scores: list[float], labels: list[int]) -> float:
    """Rank-based ROC AUC with average ranks for ties."""
    pos = sum(labels)
    neg = len(labels) - pos
    if not pos or not neg:
        return float("nan")
    order = sorted(range(len(scores)), key=lambda i: scores[i])
    ranks = [0.0] * len(scores)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and scores[order[j + 1]] == scores[order[i]]:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return (sum(r for r, y in zip(ranks, labels) if y) - pos * (pos + 1) / 2) / (pos * neg)


def recall_at_precision(scores: list[float], labels: list[int], min_precision: float = 0.9) -> float:
    pairs = sorted(zip(scores, labels), reverse=True)
    pos = sum(labels) or 1
    tp = fp = 0
    best = 0.0
    for s, y in pairs:
        tp += y
        fp += 1 - y
        if tp / (tp + fp) >= min_precision:
            best = max(best, tp / pos)
    return best


@dataclass
class Logistic:
    names: list[str]
    mean: list[float] = field(default_factory=list)
    std: list[float] = field(default_factory=list)
    w: list[float] = field(default_factory=list)
    b: float = 0.0

    def fit(self, X: list[list[float]], y: list[int], epochs: int = 200, lr: float = 0.3, l2: float = 1e-3,
            seed: int = 0) -> Logistic:
        n, d = len(X), len(self.names)
        self.mean = [sum(r[j] for r in X) / n for j in range(d)]
        self.std = [(statistics.pstdev([r[j] for r in X]) or 1.0) for j in range(d)]
        Z = [[(r[j] - self.mean[j]) / self.std[j] for j in range(d)] for r in X]
        pos = sum(y)
        wpos = n / (2 * pos) if pos else 1.0
        wneg = n / (2 * (n - pos)) if n - pos else 1.0
        self.w, self.b = [0.0] * d, 0.0
        for _ in range(epochs):
            gw, gb = [0.0] * d, 0.0
            for z, t in zip(Z, y):
                p = _sig(self.b + sum(a * c for a, c in zip(self.w, z)))
                e = (p - t) * (wpos if t else wneg)
                gb += e
                for j in range(d):
                    gw[j] += e * z[j]
            self.b -= lr * gb / n
            self.w = [wj - lr * (g / n + l2 * wj) for wj, g in zip(self.w, gw)]
        return self

    def predict(self, x: list[float]) -> float:
        return _sig(self.b + sum(w * (v - m) / s for w, v, m, s in zip(self.w, x, self.mean, self.std)))


@dataclass
class Stumps:
    """Gradient boosting with depth-1 trees on quantile-binned thresholds (logistic loss)."""
    names: list[str]
    base: float = 0.0
    trees: list[tuple[int, float, float, float]] = field(default_factory=list)  # feat, thr, left, right
    lr: float = 0.2

    def fit(self, X: list[list[float]], y: list[int], rounds: int = 80, bins: int = 16, lr: float = 0.2,
            seed: int = 0) -> Stumps:
        n, d = len(X), len(self.names)
        self.lr = lr
        pos = sum(y)
        self.base = math.log((pos + 0.5) / (n - pos + 0.5))
        thr = []
        for j in range(d):
            vals = sorted({r[j] for r in X})
            if len(vals) > bins:
                vals = [vals[int(i * (len(vals) - 1) / bins)] for i in range(1, bins)]
            thr.append([(a + b) / 2 for a, b in itertools.pairwise(vals)] if len(vals) > 1 else [])
        F = [self.base] * n
        self.trees = []
        for _ in range(rounds):
            g = [t - _sig(f) for t, f in zip(y, F)]
            h = [max(_sig(f) * (1 - _sig(f)), 1e-6) for f in F]
            best = (0.0, None)
            for j in range(d):
                for th in thr[j]:
                    gl = hl = gr = hr = 0.0
                    for i in range(n):
                        if X[i][j] <= th:
                            gl += g[i]; hl += h[i]
                        else:
                            gr += g[i]; hr += h[i]
                    if hl < 1e-3 or hr < 1e-3:
                        continue
                    gain = gl * gl / (hl + 1.0) + gr * gr / (hr + 1.0)
                    if gain > best[0]:
                        best = (gain, (j, th, gl / (hl + 1.0), gr / (hr + 1.0)))
            if best[1] is None:
                break
            j, th, lv, rv = best[1]
            self.trees.append((j, th, lv, rv))
            for i in range(n):
                F[i] += lr * (lv if X[i][j] <= th else rv)
        return self

    def predict(self, x: list[float]) -> float:
        f = self.base
        for j, th, lv, rv in self.trees:
            f += self.lr * (lv if x[j] <= th else rv)
        return _sig(f)

    def importances(self) -> dict[str, float]:
        c: dict[str, float] = {}
        for j, _, lv, rv in self.trees:
            c[self.names[j]] = c.get(self.names[j], 0.0) + abs(lv - rv)
        tot = sum(c.values()) or 1.0
        return dict(sorted(((k, v / tot) for k, v in c.items()), key=lambda kv: -kv[1]))


@dataclass
class RobustAnomaly:
    """Unsupervised: max robust z-score (median/MAD) over features, squashed to [0,1]. Fit on mostly-normal
    data; no labels needed. Useful as an independent second opinion and for cold start."""
    names: list[str]
    med: list[float] = field(default_factory=list)
    mad: list[float] = field(default_factory=list)
    scale: float = 6.0

    def fit(self, X: list[list[float]], y=None, **_) -> RobustAnomaly:
        d = len(self.names)
        self.med = [statistics.median(r[j] for r in X) for j in range(d)]
        self.mad = []
        for j in range(d):
            m = statistics.median(abs(r[j] - self.med[j]) for r in X) * 1.4826
            self.mad.append(m or (statistics.pstdev([r[j] for r in X]) or 1.0))
        return self

    def predict(self, x: list[float]) -> float:
        z = max(abs(v - m) / s for v, m, s in zip(x, self.med, self.mad))
        return 1 - math.exp(-z / self.scale)


@dataclass
class LightGBM:
    """Optional backend (`pip install lightgbm`): same interface, model stored as LightGBM's text dump so the
    saved JSON stays self-contained. Use for large releases (Spark); the stdlib `gbt` stays the default."""
    names: list[str]
    dump: str = ""
    params: dict = field(default_factory=dict)
    _b: object = field(default=None, repr=False, compare=False)

    def fit(self, X, y, rounds: int = 200, lr: float = 0.1, leaves: int = 15, seed: int = 0, **_):
        import lightgbm as lgb
        import numpy as np
        self.params = {"objective": "binary", "learning_rate": lr, "num_leaves": leaves, "seed": seed,
                       "verbose": -1, "deterministic": True, "force_row_wise": True, "num_threads": 4,
                       "scale_pos_weight": max(1.0, (len(y) - sum(y)) / max(1, sum(y)) ** 1.0) ** 0.5}
        self._b = lgb.train(self.params, lgb.Dataset(np.array(X), label=np.array(y)), num_boost_round=rounds)
        self.dump = self._b.model_to_string()
        return self

    def _booster(self):
        if self._b is None:
            import lightgbm as lgb
            self._b = lgb.Booster(model_str=self.dump)
        return self._b

    def predict(self, x: list[float]) -> float:
        return float(self._booster().predict([x])[0])

    def predict_many(self, X: list[list[float]]) -> list[float]:
        return [float(v) for v in self._booster().predict(X)]

    def importances(self) -> dict[str, float]:
        g = self._booster().feature_importance("gain")
        tot = float(sum(g)) or 1.0
        return dict(sorted(((n, float(v) / tot) for n, v in zip(self.names, g)), key=lambda kv: -kv[1]))


_KINDS = {"logistic": Logistic, "gbt": Stumps, "anomaly": RobustAnomaly, "lightgbm": LightGBM}


class MLTier:
    def __init__(self, kind: str, model, names: list[str], meta: dict | None = None):
        self.kind, self.model, self.names, self.meta = kind, model, names, meta or {}

    @classmethod
    def train(cls, rows: list[dict[str, float]], labels: list[int] | None = None, kind: str = "gbt",
              names: list[str] | None = None, **kw) -> MLTier:
        names = names or sorted({k for r in rows for k in r})
        X = [[float(r.get(k, 0.0)) for k in names] for r in rows]
        m = _KINDS[kind](names)
        m.fit(X, labels, **kw)
        return cls(kind, m, names, {"n": len(rows), "pos": sum(labels or []), "kind": kind})

    def _vec(self, row: dict[str, float]) -> list[float]:
        return [float(row.get(k, 0.0)) for k in self.names]

    def score(self, row: dict[str, float]) -> float:
        return self.model.predict(self._vec(row))

    def explain(self, row: dict[str, float], top: int = 3) -> list[tuple[str, float]]:
        """Per-feature contribution to the score (logistic: w*z; gbt: summed leaf values; anomaly: z)."""
        x = self._vec(row)
        m = self.model
        if isinstance(m, LightGBM):
            import numpy as np
            c = dict(zip(self.names, (float(v) for v in m._booster().predict(np.array([x]), pred_contrib=True)[0])))
        elif isinstance(m, Logistic):
            c = {n: w * (v - mu) / s for n, w, v, mu, s in zip(self.names, m.w, x, m.mean, m.std)}
        elif isinstance(m, Stumps):
            c: dict[str, float] = {}
            for j, th, lv, rv in m.trees:
                c[self.names[j]] = c.get(self.names[j], 0.0) + m.lr * (lv if x[j] <= th else rv)
        else:
            c = {n: abs(v - mu) / s for n, v, mu, s in zip(self.names, x, m.med, m.mad)}
        return sorted(c.items(), key=lambda kv: -abs(kv[1]))[:top]

    def evaluate(self, rows, labels) -> dict[str, float]:
        s = [self.score(r) for r in rows]
        return {"auc": round(auc(s, labels), 4), "recall_at_p90": round(recall_at_precision(s, labels, .9), 4),
                "recall_at_p50": round(recall_at_precision(s, labels, .5), 4), "n": len(rows)}

    def to_dict(self) -> dict:
        m = self.model
        return {"kind": self.kind, "names": self.names, "meta": self.meta,
                "model": {k: v for k, v in m.__dict__.items() if not k.startswith("_")}}

    @classmethod
    def from_dict(cls, d: dict) -> MLTier:
        m = _KINDS[d["kind"]](d["names"])
        for k, v in d["model"].items():
            setattr(m, k, [tuple(t) for t in v] if k == "trees" else v)
        return cls(d["kind"], m, d["names"], d.get("meta"))

    def save(self, path) -> None:
        Path(path).write_text(json.dumps(self.to_dict(), sort_keys=True))

    @classmethod
    def load(cls, path) -> MLTier:
        return cls.from_dict(json.loads(Path(path).read_text()))


def split(rows, labels, test=0.3, seed=0):
    """Stratified deterministic split."""
    rnd = random.Random(seed)
    idx = list(range(len(rows)))
    rnd.shuffle(idx)
    tr, te = [], []
    seen = {0: 0, 1: 0}
    tot = {0: labels.count(0), 1: labels.count(1)}
    for i in idx:
        y = labels[i]
        (te if seen[y] < test * tot[y] else tr).append(i)
        seen[y] += 1
    return ([rows[i] for i in tr], [labels[i] for i in tr], [rows[i] for i in te], [labels[i] for i in te])
