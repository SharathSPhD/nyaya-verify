"""Arbitration of verifier arms: reliability-weighted stacking, Dempster-Shafer, and conformal accept/reject/escalate.

Established components only: scikit-learn logistic regression for the stacker, MAPIE split-conformal prediction sets for the
risk-controlled three-way decision. Dempster-Shafer is the comparator: arms are discounted by their measured reliability
and combined by Dempster's rule; conflict is reported instead of hidden.

An arm's vote carries a `source` ("emitted" = typed claims the agent produced, "extracted" = parsed from prose by a model, "native"
otherwise): the same checker is far less reliable on extracted claims, as measured on synthetic seeded faults ((private research report, not part of this repository)), so the stacker learns one
weight per (arm, source) cell rather than one per arm.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from sklearn.linear_model import LogisticRegression

CELLS = ("judge", "typed:emitted", "typed:extracted", "typed:native", "tip", "proof")


@dataclass
class Vote:
    flag: bool | None            # None = the arm abstained / was not run
    source: str = "native"


def cells(votes: dict[str, Vote]) -> dict[str, int]:
    """Votes -> indicator per (arm, source) cell. An abstaining arm contributes 0 to every cell."""
    out = {c: 0 for c in CELLS}
    for arm, v in votes.items():
        if v is None or v.flag is None:
            continue
        key = arm if arm in ("judge", "tip", "proof") else f"{arm}:{v.source}"
        if key in out:
            out[key] = int(bool(v.flag))
    return out


def featurize(rows: list[dict[str, Vote]]) -> np.ndarray:
    return np.array([[cells(r)[c] for c in CELLS] for r in rows], dtype=float)


@dataclass
class Stacker:
    C: float = 1.0
    model: LogisticRegression = field(default=None, repr=False)

    def fit(self, rows, y):
        X = featurize(rows)
        self.model = LogisticRegression(max_iter=1000, class_weight="balanced")
        self.model.fit(X, np.asarray(y, dtype=int))
        return self

    def proba(self, rows) -> np.ndarray:
        return self.model.predict_proba(featurize(rows))[:, 1]

    def weights(self) -> dict[str, float]:
        return dict(zip(CELLS, map(float, self.model.coef_[0])))


@dataclass
class DempsterShafer:
    """Each arm is a simple support function on {fault, clean}, discounted by its measured reliability r = max(0, 2*precision-1)
    per (arm, source, flag) cell with Laplace smoothing. Returns (belief fault, plausibility fault, conflict)."""
    rel: dict[tuple[str, int], float] = field(default_factory=dict)

    def fit(self, rows, y):
        y = np.asarray(y, dtype=int)
        for c in CELLS:
            for f in (0, 1):
                hit = [(cells(r)[c] == f) and _active(r, c) for r in rows]
                n = sum(hit)
                right = sum(1 for h, yy in zip(hit, y) if h and yy == f)
                self.rel[(c, f)] = max(0.0, 2 * ((right + 1) / (n + 2)) - 1)
        return self

    def to_json(self) -> dict:
        return {f"{c}|{f}": r for (c, f), r in self.rel.items()}

    @classmethod
    def from_json(cls, d: dict) -> DempsterShafer:
        return cls({(k.split("|")[0], int(k.split("|")[1])): float(v) for k, v in d.items()})

    def combine(self, votes: dict[str, Vote]) -> tuple[float, float, float]:
        m = {"F": 0.0, "C": 0.0, "T": 1.0}      # start from total ignorance
        K = 0.0
        cs = cells(votes)
        for c in CELLS:
            if not _active(votes, c):
                continue
            f = cs[c]
            r = self.rel.get((c, f), 0.0)
            s = {"F": r if f else 0.0, "C": 0.0 if f else r, "T": 1 - r}
            n = {"F": 0.0, "C": 0.0, "T": 0.0}
            for a, ma in m.items():
                for b, mb in s.items():
                    if a == "T":
                        n[b] += ma * mb
                    elif b == "T" or a == b:
                        n[a] += ma * mb
                    else:
                        K += ma * mb
            z = sum(n.values())
            m = {k: v / z for k, v in n.items()} if z > 0 else m
        return m["F"], m["F"] + m["T"], K


def _active(votes, cell: str) -> bool:
    for arm, v in votes.items():
        if v is None or v.flag is None:
            continue
        key = arm if arm in ("judge", "tip", "proof") else f"{arm}:{v.source}"
        if key == cell:
            return True
    return False


def three_way(p: np.ndarray, lo: float, hi: float) -> list[str]:
    return ["reject" if x >= hi else "accept" if x <= lo else "escalate" for x in p]


def conformal_sets(train_rows, y_train, test_rows, alpha: float = 0.1, seed: int = 0):
    """Split-conformal prediction sets (MAPIE, LAC score) over the stacker. Returns a list of sets of labels {0: clean, 1: fault};
    a singleton is an auto decision at coverage 1-alpha, the full set or the empty set is escalated."""
    from mapie.classification import SplitConformalClassifier
    from sklearn.model_selection import train_test_split

    X = featurize(train_rows)
    y = np.asarray(y_train, dtype=int)
    Xf, Xc, yf, yc = train_test_split(X, y, test_size=0.4, random_state=seed, stratify=y)
    scc = SplitConformalClassifier(estimator=LogisticRegression(max_iter=1000), confidence_level=1 - alpha,
                                   conformity_score="lac", prefit=False)
    scc.fit(Xf, yf)
    scc.conformalize(Xc, yc)
    _, sets = scc.predict_set(featurize(test_rows))
    return [set(np.flatnonzero(s[:, 0]).tolist()) if s.ndim == 2 else set(np.flatnonzero(s).tolist()) for s in sets]
