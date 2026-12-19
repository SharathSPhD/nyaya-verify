"""Reconcile account-level SAML-D detection results across protocols (local file, aggregate output only).

Factors varied on the same data: split (A: train 50% / val 20% / test last 30%; B: train 60% / test last 40%),
model setup (small: 15 leaves, 200 rounds, 8,000 sampled negatives, as MLTier; big: 63 leaves, 300 rounds, all negatives,
scale_pos_weight 20, as experiments/saml_gbm.py) and features (agg: counts, sums, counterparties, cash, near-threshold, round
amounts, active days; agg+fmt: plus per-payment-format counts). Features and labels are computed per window from that
window's transactions only; threshold-free PR-AUC is the headline, plus precision/recall at 0.5.
  python scripts/regtech_saml_reconcile.py /path/SAML-D.csv --out results/regtech/samld-reconcile.json
"""
import argparse
import itertools
import json
import time
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score


def load(path):
    tx = pd.read_csv(path, usecols=["Time", "Date", "Sender_account", "Receiver_account", "Amount", "Payment_type",
                                    "Is_laundering"], dtype={"Sender_account": "int64", "Receiver_account": "int64"})
    tx["ts"] = pd.to_datetime(tx["Date"] + " " + tx["Time"])
    tx = tx.rename(columns={"Sender_account": "src", "Receiver_account": "dst", "Amount": "amount", "Payment_type": "fmt",
                            "Is_laundering": "y"}).sort_values("ts", kind="stable").reset_index(drop=True)
    return tx[["ts", "src", "dst", "amount", "fmt", "y"]]


def feats(tx, with_fmt):
    tx = tx.assign(day=tx["ts"].dt.floor("D"), cash=tx["fmt"].str.contains("Cash").astype(int),
                   below=((tx.amount >= 8500) & (tx.amount < 10000)).astype(int), rnd=((tx.amount % 100) == 0).astype(int))
    out = tx.groupby("src").agg(n_out=("amount", "size"), sum_out=("amount", "sum"), max_out=("amount", "max"),
                                cp_out=("dst", "nunique"), cash_out=("cash", "sum"), below_out=("below", "sum"),
                                round_out=("rnd", "sum"), days_out=("day", "nunique"))
    inn = tx.groupby("dst").agg(n_in=("amount", "size"), sum_in=("amount", "sum"), max_in=("amount", "max"),
                                cp_in=("src", "nunique"), cash_in=("cash", "sum"), below_in=("below", "sum"),
                                round_in=("rnd", "sum"), days_in=("day", "nunique"))
    f = out.join(inn, how="outer").fillna(0)
    f["pass_ratio"] = np.minimum(f.sum_in, f.sum_out) / np.maximum(1.0, np.maximum(f.sum_in, f.sum_out))
    if with_fmt:
        f = f.join(pd.crosstab(tx["src"], tx["fmt"]).add_prefix("fo_"), how="left").join(
            pd.crosstab(tx["dst"], tx["fmt"]).add_prefix("fi_"), how="left").fillna(0)
    return f


def labels(tx, index):
    lt = tx[tx.y == 1]
    return index.isin(pd.unique(np.concatenate([lt.src.values, lt.dst.values]))).astype(int)


def fit(X, y, big, seed=0):
    if big:
        m = lgb.LGBMClassifier(n_estimators=300, learning_rate=0.05, num_leaves=63, subsample=0.8, subsample_freq=1,
                               colsample_bytree=0.8, scale_pos_weight=20, n_jobs=4, verbose=-1, random_state=seed)
        return m.fit(X, y)
    rng = np.random.default_rng(seed)
    neg = np.flatnonzero(y == 0)
    keep = np.concatenate([np.flatnonzero(y == 1), rng.choice(neg, min(len(neg), 8000), replace=False)])
    spw = max(1.0, (len(keep) - y[keep].sum()) / max(1, y[keep].sum())) ** 0.5
    m = lgb.LGBMClassifier(n_estimators=200, learning_rate=0.1, num_leaves=15, scale_pos_weight=spw, n_jobs=4, verbose=-1,
                           random_state=seed, force_row_wise=True)
    return m.fit(X.iloc[keep], y[keep])


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("path"); ap.add_argument("--out", default="")
    a = ap.parse_args()
    t0 = time.time()
    tx = load(a.path); n = len(tx)
    splits = {"A_50_20_30": (0.0, 0.5, 0.7), "B_60_40": (0.0, 0.6, 0.6)}   # train end, test start fractions
    res = []
    for (sname, (_, tr_end, te_start)), with_fmt, big in itertools.product(splits.items(), (False, True), (False, True)):
        tr, te = tx.iloc[: int(tr_end * n)], tx.iloc[int(te_start * n):]
        Xtr, Xte = feats(tr, with_fmt), feats(te, with_fmt)
        cols = sorted(set(Xtr.columns) | set(Xte.columns))
        Xtr, Xte = Xtr.reindex(columns=cols, fill_value=0), Xte.reindex(columns=cols, fill_value=0)
        ytr, yte = labels(tr, Xtr.index), labels(te, Xte.index)
        m = fit(Xtr, ytr, big)
        p = m.predict_proba(Xte)[:, 1]
        fl = p >= 0.5
        r = {"split": sname, "features": "agg+fmt" if with_fmt else "agg", "model": "big" if big else "small",
             "test_accounts": len(yte), "test_prevalence": round(float(yte.mean()), 5), "train_pos": int(ytr.sum()),
             "pr_auc": round(float(average_precision_score(yte, p)), 4), "roc_auc": round(float(roc_auc_score(yte, p)), 4),
             "at_0.5": {"flagged": int(fl.sum()), "precision": round(float(yte[fl].mean()) if fl.any() else 0.0, 4),
                        "recall": round(float(yte[fl].sum() / yte.sum()), 4)}}
        print(json.dumps(r), round(time.time() - t0), "s", flush=True)
        res.append(r)
    if a.out:
        Path(a.out).write_text(json.dumps(res, indent=1))
