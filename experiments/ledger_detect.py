"""Frozen graph rules on a large UNLABELLED ledger (SAML-D scale). Same windows, same facts, same rules as
twin_detect.py (decide/flow_facts are imported unchanged); only the data structures are vectorised and the work is
spread over processes. Labels are read only after detection, for scoring.
usage: python experiments/ledger_detect.py DIR [--scale 1.0] [--workers 18] [--out out.json]
DIR has transactions.csv (txn_id,ts,src_account,dst_account,amount,payment_format) and labels/account_labels.csv
(or transactions_labels.csv) written by `finsynth-external`. Never commit DIR (licence).
"""
from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from twin_detect import RULES, decide  # noqa: E402  (frozen rule evaluator)
from nyaya_verify.features.graph import flow_facts  # noqa: E402

G = {}


def _init(path, a):
    df = pd.read_csv(Path(path) / "transactions.csv", usecols=["ts", "src_account", "dst_account", "amount", "payment_format"], dtype=str)
    df = df.sort_values("ts", kind="stable").reset_index(drop=True)
    G["ts_str"] = df["ts"].to_numpy()
    G["ts"] = pd.to_datetime(df["ts"]).to_numpy("datetime64[s]").astype("int64")
    G["src"], G["dst"] = df["src_account"].to_numpy(), df["dst_account"].to_numpy()
    G["amt"], G["fmt"] = df["amount"].to_numpy(), df["payment_format"].to_numpy()
    codes, uniq = pd.factorize(np.concatenate([G["src"], G["dst"]]))
    n = len(df)
    s, d = codes[:n], codes[n:]
    idx = np.concatenate([np.arange(n), np.arange(n)[s != d]])
    acc = np.concatenate([s, d[s != d]])
    order = np.lexsort((idx, acc))
    G["by_idx"], bounds = idx[order], np.searchsorted(acc[order], np.arange(len(uniq) + 1))
    G["bounds"], G["uniq"] = bounds, uniq
    G["args"] = a


def _row(i):
    return {"ts": G["ts_str"][i], "src_account": G["src"][i], "dst_account": G["dst"][i], "amount": G["amt"][i],
            "payment_format": G["fmt"][i].lower().replace(" ", "_"), "src_country": "", "dst_country": ""}


def _work(rng):
    a, lo_a, hi_a = G["args"], rng[0], rng[1]
    wd, sd = a.window_days * 86400, a.step_days * 86400
    rules = [r for r in RULES if r["id"] not in set(a.skip_rules.split(","))]
    ts, by, bd = G["ts"], G["by_idx"], G["bounds"]
    out, nwin = {}, 0
    for k in range(lo_a, hi_a):
        ix = by[bd[k]:bd[k + 1]]
        if len(ix) < 2:
            continue
        tt = ts[ix]
        start, end = tt[0], tt[-1]
        while start <= end:
            l, r = np.searchsorted(tt, start), np.searchsorted(tt, start + wd)
            start += sd
            sel = ix[l:r]
            if len(sel) < 2 or len(sel) > a.max_window_txns:
                continue
            cps = set(G["src"][sel]) | set(G["dst"][sel])
            cps.discard(G["uniq"][k])
            ids = set(sel.tolist())
            lo, hi = ts[sel[0]] - 7 * 86400, ts[sel[-1]] + 7 * 86400
            for cp in cps:
                ck = G["cp_code"](cp)
                cix = by[bd[ck]:bd[ck + 1]]
                ct = ts[cix]
                near = cix[np.searchsorted(ct, lo):np.searchsorted(ct, hi)]
                if len(near) <= a.hub_degree:
                    ids.update(near.tolist())
            nwin += 1
            d = decide(flow_facts([_row(i) for i in sorted(ids)]), rules, a.scale)
            if d:
                out.setdefault(G["uniq"][k], d)
    return out, nwin


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("root")
    ap.add_argument("--window-days", type=int, default=30)
    ap.add_argument("--step-days", type=int, default=15)
    ap.add_argument("--scale", type=float, default=1.0)
    ap.add_argument("--max-window-txns", type=int, default=60)
    ap.add_argument("--hub-degree", type=int, default=30)
    ap.add_argument("--skip-rules", default="G-TRADE-OVERINVOICE")
    ap.add_argument("--workers", type=int, default=18)
    ap.add_argument("--limit-accounts", type=int, default=0, help="debug: first N accounts")
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    _init(a.root, a)
    lookup = {u: i for i, u in enumerate(G["uniq"])}
    G["cp_code"] = lookup.__getitem__
    n = len(G["uniq"]) if not a.limit_accounts else a.limit_accounts
    chunks = [(i, min(n, i + 2000)) for i in range(0, n, 2000)]
    flagged, nwin = {}, 0
    with mp.get_context("fork").Pool(a.workers) as pool:
        for k, (o, w) in enumerate(pool.imap_unordered(_work, chunks)):
            flagged.update(o)
            nwin += w
            if k % 50 == 0:
                print(f"chunk {k}/{len(chunks)} flagged {len(flagged)}", file=sys.stderr, flush=True)
    # ---- scoring (labels read only here)
    root = Path(a.root)
    lab_path = root / "labels/account_labels.csv"
    lab = pd.read_csv(lab_path, dtype=str)
    cols = {c.lower(): c for c in lab.columns}
    acc_col = cols.get("account_id", lab.columns[0])
    pos_col = next((cols[c] for c in ("is_laundering", "positive", "label", "laundering") if c in cols), None)
    typ_col = next((cols[c] for c in ("typology", "typologies") if c in cols), None)
    dec_col = next((cols[c] for c in ("decoy_type",) if c in cols), None)
    pos_mask = lab[pos_col].astype(str).str.lower().isin(["1", "true", "yes"]) if pos_col else lab[typ_col].notna()
    pos = set(lab.loc[pos_mask, acc_col])
    active = set(G["uniq"])
    fl = set(flagged)
    tp = len(fl & pos)
    n_all = len(active)
    prevalence = len(pos & active) / n_all
    prec = tp / max(1, len(fl))
    fp = len(fl) - tp
    w = ((1 - 0.009) / 0.009) / ((n_all - len(pos & active)) / max(1, len(pos & active)))
    res = {"workers": a.workers, "scale": a.scale, "windows": nwin, "active_accounts": n_all, "positives": len(pos & active),
           "flagged": len(fl), "tp": tp, "precision": round(prec, 4), "recall": round(tp / max(1, len(pos & active)), 4),
           "prevalence": round(prevalence, 5), "lift_over_flag_all": round(prec / max(1e-9, prevalence), 3),
           "flag_rate_all": round(len(fl) / n_all, 4),
           "precision_at_0.9pct_prevalence": round(tp / max(1e-9, tp + fp * w), 4)}
    if typ_col:
        t = lab[pos_mask].set_index(acc_col)[typ_col].to_dict()
        by_t = {}
        for acct, ty in t.items():
            if acct in active:
                b = by_t.setdefault(str(ty), [0, 0])
                b[0] += 1
                b[1] += acct in fl
        res["recall_by_typology"] = {k: {"n": v[0], "flagged": v[1]} for k, v in sorted(by_t.items())}
    # ranked alert budget: no score exists for a rule hit, so report the unranked point only
    print(json.dumps(res, indent=1))
    if a.out:
        Path(a.out).write_text(json.dumps(res))
        pd.Series(flagged).rename("typology").to_csv(Path(a.out).with_suffix(".flagged.csv"))


if __name__ == "__main__":
    main()
