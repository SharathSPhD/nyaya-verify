"""Frozen-threshold evaluation. Headline metric is minority-class F1 (AMLworld); PR-AUC and alert-budget precision/recall
are reported because F1 alone hides the review-capacity trade-off. Bootstrap CIs resample test edges."""
from __future__ import annotations

import numpy as np


def pr_auc(score, y):
    o = np.argsort(-score, kind="stable")
    ys = np.asarray(y)[o]
    tp = np.cumsum(ys)
    prec = tp / np.arange(1, len(ys) + 1)
    pos = ys.sum()
    return float((prec * ys).sum() / pos) if pos else float("nan")


def roc_auc(score, y):
    from scipy.stats import rankdata
    y = np.asarray(y)
    pos, neg = y.sum(), len(y) - y.sum()
    if not pos or not neg:
        return float("nan")
    r = rankdata(score)
    return float((r[y == 1].sum() - pos * (pos + 1) / 2) / (pos * neg))


def best_f1_threshold(score, y):
    o = np.argsort(-score, kind="stable")
    s, ys = np.asarray(score)[o], np.asarray(y)[o]
    tp, fp = np.cumsum(ys), np.cumsum(1 - ys)
    f1 = 2 * tp / (tp + fp + ys.sum())
    last = np.r_[s[1:] != s[:-1], True]                       # only cut between distinct scores
    f1 = np.where(last, f1, -1)
    i = int(np.argmax(f1))
    return float(f1[i]), float(s[i])


def at_threshold(score, y, thr):
    y = np.asarray(y)
    pred = np.asarray(score) >= thr
    tp, fp, fn = int((pred & (y == 1)).sum()), int((pred & (y == 0)).sum()), int((~pred & (y == 1)).sum())
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    return {"precision": p, "recall": r, "f1": 2 * p * r / (p + r) if p + r else 0.0, "flagged": tp + fp}


def at_budget(score, y, frac):
    k = max(1, int(frac * len(y)))
    top = np.argsort(-np.asarray(score), kind="stable")[:k]
    y = np.asarray(y)
    return {"flagged": k, "precision": float(y[top].mean()), "recall": float(y[top].sum() / max(1, y.sum()))}


def evaluate(score_val, y_val, score_test, y_test, boot: int = 200, seed: int = 0):
    """Threshold = best F1 on validation, frozen, applied to test."""
    f1v, thr = best_f1_threshold(score_val, y_val)
    res = {"val_f1": f1v, "threshold": thr, **at_threshold(score_test, y_test, thr), "pr_auc": pr_auc(score_test, y_test),
           "roc_auc": roc_auc(score_test, y_test), "base_rate": float(np.mean(y_test)),
           "budget_0.1%": at_budget(score_test, y_test, 0.001), "budget_1%": at_budget(score_test, y_test, 0.01)}
    if boot:
        rng = np.random.default_rng(seed)
        n, f1s, aps = len(y_test), [], []
        st, yt = np.asarray(score_test), np.asarray(y_test)
        for _ in range(boot):
            i = rng.integers(0, n, n)
            f1s.append(at_threshold(st[i], yt[i], thr)["f1"]); aps.append(pr_auc(st[i], yt[i]))
        res["f1_ci95"] = [float(np.percentile(f1s, 2.5)), float(np.percentile(f1s, 97.5))]
        res["pr_auc_ci95"] = [float(np.nanpercentile(aps, 2.5)), float(np.nanpercentile(aps, 97.5))]
    return res
