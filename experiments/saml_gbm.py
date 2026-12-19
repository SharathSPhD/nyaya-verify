"""Established-method baseline on SAML-D: account-level LightGBM on aggregate features, trained on the first 60%% of
transactions (by time) and tested on the last 40%%. Also writes the test half as a ledger directory so the frozen graph rules
(ledger_detect.py) can be run on the identical population. Local only (licence): never commit outputs.
usage: python experiments/saml_gbm.py CONV_DIR --test-dir OUT_DIR --out res.json
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score


def feats(tx: pd.DataFrame) -> pd.DataFrame:
    tx = tx.copy()
    tx["day"] = tx["ts"].str.slice(0, 10)
    tx["cash"] = tx["payment_format"].str.contains("Cash").astype(int)
    tx["below"] = ((tx["amount"] >= 8000) & (tx["amount"] < 10000)).astype(int)
    tx["round"] = ((tx["amount"] % 100) == 0).astype(int)
    out = tx.groupby("src_account").agg(n_out=("amount", "size"), sum_out=("amount", "sum"), max_out=("amount", "max"),
                                        cp_out=("dst_account", "nunique"), cash_out=("cash", "sum"), below_out=("below", "sum"),
                                        round_out=("round", "sum"), days_out=("day", "nunique"))
    inn = tx.groupby("dst_account").agg(n_in=("amount", "size"), sum_in=("amount", "sum"), max_in=("amount", "max"),
                                        cp_in=("src_account", "nunique"), cash_in=("cash", "sum"), below_in=("below", "sum"),
                                        round_in=("round", "sum"), days_in=("day", "nunique"))
    f = out.join(inn, how="outer").fillna(0)
    f["pass_through"] = np.minimum(f.sum_in, f.sum_out) / np.maximum(1.0, np.maximum(f.sum_in, f.sum_out))
    f["fan_ratio"] = (f.cp_in + 1) / (f.cp_out + 1)
    f["avg_out"] = f.sum_out / np.maximum(1, f.n_out)
    f["avg_in"] = f.sum_in / np.maximum(1, f.n_in)
    fm = pd.crosstab(tx["src_account"], tx["payment_format"]).add_prefix("fmt_out_")
    fi = pd.crosstab(tx["dst_account"], tx["payment_format"]).add_prefix("fmt_in_")
    return f.join(fm, how="left").join(fi, how="left").fillna(0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("root")
    ap.add_argument("--test-dir", required=True)
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    root = Path(a.root)
    tx = pd.read_csv(root / "transactions.csv", usecols=["txn_id", "ts", "src_account", "dst_account", "amount", "payment_format"],
                     dtype={"amount": float})
    lb = pd.read_csv(root / "labels/transactions_labels.csv", usecols=["txn_id", "label", "typology"], dtype=str)
    tx = tx.merge(lb, on="txn_id").sort_values("ts", kind="stable").reset_index(drop=True)
    cut = int(len(tx) * 0.6)
    tr, te = tx.iloc[:cut], tx.iloc[cut:]

    def labels(t):
        lt = t[t["label"] == "1"]
        return set(lt["src_account"]) | set(lt["dst_account"])

    Xtr, Xte = feats(tr), feats(te)
    cols = sorted(set(Xtr.columns) | set(Xte.columns))
    Xtr, Xte = Xtr.reindex(columns=cols, fill_value=0), Xte.reindex(columns=cols, fill_value=0)
    ytr = Xtr.index.isin(labels(tr)).astype(int)
    pos_te = labels(te)
    yte = Xte.index.isin(pos_te).astype(int)
    m = lgb.LGBMClassifier(n_estimators=300, learning_rate=0.05, num_leaves=63, subsample=0.8, colsample_bytree=0.8,
                           scale_pos_weight=20, n_jobs=8, verbose=-1)
    m.fit(Xtr, ytr)
    p = m.predict_proba(Xte)[:, 1]
    n, npos = len(yte), int(yte.sum())
    prev = npos / n
    res = {"train_accounts": len(Xtr), "train_pos": int(ytr.sum()), "test_accounts": n, "test_pos": npos, "prevalence": round(prev, 5),
           "pr_auc": round(float(average_precision_score(yte, p)), 4), "roc_auc": round(float(roc_auc_score(yte, p)), 4)}
    order = np.argsort(-p)
    for k in (1000, 5000, 20000, 50000, 100000):
        top = yte[order[:k]]
        res[f"precision_top{k}"] = round(float(top.mean()), 4)
        res[f"lift_top{k}"] = round(float(top.mean() / prev), 2)
        res[f"recall_top{k}"] = round(float(top.sum() / npos), 4)
    thr = 0.5
    fl = p >= thr
    res["thr0.5"] = {"flagged": int(fl.sum()), "precision": round(float(yte[fl].mean()) if fl.any() else 0, 4),
                     "recall": round(float(yte[fl].sum() / npos), 4)}
    fp, tp = int(fl.sum() - yte[fl].sum()), int(yte[fl].sum())
    w = ((1 - 0.009) / 0.009) / ((n - npos) / npos)
    res["thr0.5"]["precision_at_0.9pct_prevalence"] = round(tp / max(1e-9, tp + fp * w), 4)
    imp = sorted(zip(m.feature_importances_, cols), reverse=True)[:8]
    res["top_features"] = [c for _, c in imp]
    print(json.dumps(res, indent=1))
    if a.out:
        Path(a.out).write_text(json.dumps(res))
    # write the test half as a ledger for the frozen rules
    td = Path(a.test_dir)
    (td / "labels").mkdir(parents=True, exist_ok=True)
    te[["txn_id", "ts", "src_account", "dst_account", "amount", "payment_format"]].to_csv(td / "transactions.csv", index=False)
    typ = te[te["label"] == "1"].melt(id_vars=["typology"], value_vars=["src_account", "dst_account"]).groupby("value")["typology"].agg(
        lambda s: ";".join(sorted(set(map(str, s)))))
    allacc = pd.Index(pd.unique(np.concatenate([te.src_account.values, te.dst_account.values])))
    lab = pd.DataFrame({"account_id": allacc})
    lab["label"] = lab["account_id"].isin(pos_te).astype(int)
    lab["typologies"] = lab["account_id"].map(typ).fillna("")
    lab.to_csv(td / "labels/account_labels.csv", index=False)


if __name__ == "__main__":
    main()
