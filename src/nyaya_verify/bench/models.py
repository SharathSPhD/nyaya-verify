"""Model zoo: established libraries only (scikit-learn, LightGBM, torch_geometric). Each builder returns an object with
fit(X, y) and score(X) -> float array in rank order. Hyper-parameter grids are small and searched on twin validation only."""
from __future__ import annotations

import numpy as np


class _Sk:
    def __init__(self, est, supervised=True):
        self.est, self.supervised = est, supervised

    def fit(self, X, y):
        self.est.fit(X, y) if self.supervised else self.est.fit(X)
        return self

    def score(self, X):
        if self.supervised:
            return self.est.predict_proba(X)[:, 1]
        return -self.est.score_samples(X)             # higher = more anomalous


def logreg(C=1.0, **_):
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    return _Sk(make_pipeline(StandardScaler(), LogisticRegression(C=C, class_weight="balanced", max_iter=300)))


def hgb(max_iter=300, learning_rate=0.1, max_leaf_nodes=31, l2_regularization=1.0, seed=0, **_):
    from sklearn.ensemble import HistGradientBoostingClassifier
    return _Sk(HistGradientBoostingClassifier(max_iter=max_iter, learning_rate=learning_rate, max_leaf_nodes=max_leaf_nodes,
                                              l2_regularization=l2_regularization, class_weight="balanced", random_state=seed))


def lightgbm(n_estimators=400, learning_rate=0.05, num_leaves=63, min_child_samples=20, colsample_bytree=0.8,
             scale_pos_weight=None, seed=0, **_):
    import lightgbm as lgb
    return _Sk(lgb.LGBMClassifier(n_estimators=n_estimators, learning_rate=learning_rate, num_leaves=num_leaves,
                                  min_child_samples=min_child_samples, colsample_bytree=colsample_bytree, subsample=0.8,
                                  subsample_freq=1, scale_pos_weight=scale_pos_weight, random_state=seed, n_jobs=8, verbose=-1))


def iforest(n_estimators=200, max_samples=4096, seed=0, **_):
    from sklearn.ensemble import IsolationForest
    return _Sk(IsolationForest(n_estimators=n_estimators, max_samples=max_samples, random_state=seed, n_jobs=8), supervised=False)


ZOO = {"logreg": logreg, "hgb": hgb, "lightgbm": lightgbm, "iforest": iforest}
GRIDS = {
    "logreg": [{"C": c} for c in (0.1, 1.0, 10.0)],
    "hgb": [{"learning_rate": lr, "max_leaf_nodes": nl} for lr in (0.05, 0.1) for nl in (15, 63)],
    "lightgbm": [{"learning_rate": lr, "num_leaves": nl, "min_child_samples": mc} for lr in (0.03, 0.1) for nl in (31, 127)
                 for mc in (20, 100)],
    "iforest": [{"max_samples": ms} for ms in (1024, 8192)],
}
