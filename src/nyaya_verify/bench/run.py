"""CLI:  python -m nyaya_verify.bench.run --samld PATH [--twin-size small --twin-seeds 7,11] --models hgb,lightgbm,iforest

Three protocols, all temporal 60/20/20 and frozen-threshold:
  samld_in    train+tune on SAML-D train/val, test on SAML-D test (in-domain external benchmark)
  twin_in     same on a twin world (optionally adaptive crime), test on its last 20%
  twin2samld  models tuned and trained ONLY on twin data, thresholds frozen on twin validation, evaluated on SAML-D test period
The claim rule: a model counts as better than another only if it is better on the external frozen protocol (twin2samld) or on samld_in.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np

from . import models as M
from .data import load_samld, temporal_split, twin_world
from .features import featurize
from .protocol import evaluate, pr_auc


def sub_train(X, y, max_neg=400_000, seed=0):
    rng = np.random.default_rng(seed)
    pos = np.flatnonzero(y == 1)
    neg = np.flatnonzero(y == 0)
    if len(neg) > max_neg:
        neg = rng.choice(neg, max_neg, replace=False)
    i = np.sort(np.r_[pos, neg])
    return X[i], y[i]


def tune_and_fit(name, Xtr, ytr, Xva, yva, tune=True):
    """Grid search on validation PR-AUC (selection never touches test); returns fitted model, params, validation scores."""
    best = None
    for params in (M.GRIDS[name] if tune else [{}]):
        m = M.ZOO[name](**params).fit(Xtr, ytr)
        s = m.score(Xva)
        ap = pr_auc(s, yva)
        if best is None or ap > best[0]:
            best = (ap, params, m, s)
    return best[2], best[1], best[3], best[0]


def prep(df):
    F = featurize(df)
    return F.to_numpy(), df["label"].to_numpy(), list(F.columns)


def quantile_norm(parts):
    """Per-dataset rank normalisation fitted on that dataset's own train split, features only (no labels): removes
    scale effects such as world size and currency so a model can be moved between generators. parts = (tr, va, te) tuples."""
    from sklearn.preprocessing import QuantileTransformer
    qt = QuantileTransformer(n_quantiles=500, subsample=200_000, output_distribution="uniform", random_state=0).fit(parts[0][0])
    return [(qt.transform(p[0]).astype("float32"),) + tuple(p[1:]) for p in parts]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--samld"); ap.add_argument("--samld-rows", type=int)
    ap.add_argument("--twin-size", default="small"); ap.add_argument("--twin-seeds", default="7")
    ap.add_argument("--twin-over", default="{}", help='JSON Config overrides, e.g. {"adaptive":true,"per_bank":true}')
    ap.add_argument("--models", default="logreg,hgb,lightgbm,iforest")
    ap.add_argument("--norm", choices=["none", "quantile"], default="none")
    ap.add_argument("--no-tune", action="store_true"); ap.add_argument("--out", default="results/bench/ml.json")
    a = ap.parse_args(argv)
    names, rep, t0 = a.models.split(","), {"protocol": __doc__, "runs": {}}, time.time()

    def log(*x):
        print(f"[{time.time() - t0:6.0f}s]", *x, flush=True)

    twin = {}
    over = json.loads(a.twin_over)
    for sd in [int(s) for s in a.twin_seeds.split(",")]:
        df = twin_world(a.twin_size, sd, **over)
        tr, va, te = temporal_split(df)
        twin[sd] = [prep(p) + (len(p),) for p in (tr, va, te)]
        if a.norm == "quantile":
            twin[sd] = quantile_norm(twin[sd])
        log(f"twin seed {sd}: {len(df)} edges, {int(df.label.sum())} laundering")
    saml = None
    if a.samld:
        df = load_samld(a.samld, a.samld_rows)
        tr, va, te = temporal_split(df)
        saml = [prep(p) + (len(p),) for p in (tr, va, te)]
        if a.norm == "quantile":
            saml = quantile_norm(saml)
        log(f"SAML-D: {len(df)} edges, {int(df.label.sum())} laundering")
    for name in names:
        r = rep["runs"].setdefault(name, {})
        sup = name != "iforest"
        for sd, (tr, va, te) in twin.items():
            Xt, yt = sub_train(tr[0], tr[1])
            m, params, sva, _ = tune_and_fit(name, Xt, yt, va[0], va[1], not a.no_tune)
            r[f"twin_in/seed{sd}"] = {"params": params, **evaluate(sva, va[1], m.score(te[0]), te[1])}
            log(name, f"twin_in seed{sd}", {k: round(r[f'twin_in/seed{sd}'][k], 3) for k in ("f1", "pr_auc")})
            if saml:
                s_va = saml[1]
                s_te = saml[2]
                # frozen transfer: threshold from twin validation scores, applied to SAML-D test scores
                from .protocol import at_threshold, best_f1_threshold, pr_auc as pa, roc_auc
                f1v, thr = best_f1_threshold(sva, va[1])
                st = m.score(s_te[0])
                r[f"twin2samld/seed{sd}"] = {"params": params, "threshold_from_twin": thr, **at_threshold(st, s_te[1], thr),
                                             "pr_auc": pa(st, s_te[1]), "roc_auc": roc_auc(st, s_te[1]), "base_rate": float(s_te[1].mean())}
                log(name, f"twin2samld seed{sd}", {k: round(r[f'twin2samld/seed{sd}'][k], 3) for k in ("f1", "pr_auc")})
        if saml and twin:
            # (b) does the twin help the EXTERNAL task? hyper-parameters chosen on twin only, then fit on SAML-D train;
            # (c) SAML-D train + twin worlds (laundering from the twin as extra positives), threshold on SAML-D validation.
            tr, va, te = saml
            sd0 = next(iter(twin))
            twin_params = r[f"twin_in/seed{sd0}"]["params"]
            Xt, yt = sub_train(tr[0], tr[1])
            m = M.ZOO[name](**twin_params).fit(Xt, yt)
            r["samld_in_twinhp"] = {"params": twin_params, **evaluate(m.score(va[0]), va[1], m.score(te[0]), te[1])}
            log(name, "samld_in_twinhp", {k: round(r["samld_in_twinhp"][k], 3) for k in ("f1", "pr_auc")})
            if sup:
                Xa = np.vstack([Xt] + [twin[s_][0][0] for s_ in twin]); ya = np.concatenate([yt] + [twin[s_][0][1] for s_ in twin])
                m = M.ZOO[name](**twin_params).fit(Xa, ya)
                r["samld_aug_twin"] = {"params": twin_params, **evaluate(m.score(va[0]), va[1], m.score(te[0]), te[1])}
                log(name, "samld_aug_twin", {k: round(r["samld_aug_twin"][k], 3) for k in ("f1", "pr_auc")})
        if saml:
            tr, va, te = saml
            Xt, yt = sub_train(tr[0], tr[1])
            Xv, yv = sub_train(va[0], va[1], max_neg=10**9)
            m, params, sva, _ = tune_and_fit(name, Xt, yt, va[0], va[1], not a.no_tune)
            r["samld_in"] = {"params": params, **evaluate(sva, va[1], m.score(te[0]), te[1])}
            log(name, "samld_in", {k: round(r["samld_in"][k], 3) for k in ("f1", "pr_auc")})
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(json.dumps(rep, indent=1, default=float))
    return rep


if __name__ == "__main__":
    main()
