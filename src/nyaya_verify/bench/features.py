"""Past-only graph features per edge (GFP-lite). Each edge sees only transactions at or before itself, so no look-ahead.

All columns are computed from the edge table alone with expanding counts, so the same code runs on the twin and SAML-D.
The features are generic AML-literature ones (degree, volume, fan, pass-through, round-trip, burst); no id is a feature.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .data import FMTS

NAMES: list[str] = []


def _first_flag(df: pd.DataFrame, keys: list[str]) -> pd.Series:
    return (~df.duplicated(keys)).astype("int32")


def featurize(df: pd.DataFrame) -> pd.DataFrame:
    """df sorted by ts. Returns a float32 frame, one row per edge, same index order."""
    g_s, g_d = df.groupby("src", sort=False), df.groupby("dst", sort=False)
    amt = df["amount"].clip(lower=0)
    out = pd.DataFrame(index=df.index)
    out["log_amount"] = np.log1p(amt)
    out["hour"] = (df["ts"] // 3600) % 24
    out["dow"] = ((df["ts"] // 86400) + 4) % 7
    out["cross"] = df["cross"]
    for i, f in enumerate(FMTS):
        out[f"fmt_{f}"] = (df["fmt"] == i).astype("int8")
    out["round_amount"] = ((amt % 100) == 0).astype("int8")
    out["near_10k"] = ((amt >= 8000) & (amt < 10000)).astype("int8")
    # sender side (expanding, inclusive of this edge)
    out["s_n_out"] = g_s.cumcount() + 1
    out["s_sum_out"] = np.log1p(amt.groupby(df["src"]).cumsum())
    out["s_distinct_dst"] = _first_flag(df, ["src", "dst"]).groupby(df["src"]).cumsum()
    out["s_mean_out_ratio"] = amt / (amt.groupby(df["src"]).cumsum() / out["s_n_out"]).clip(lower=1e-6)
    out["s_gap"] = np.log1p(g_s["ts"].diff().fillna(1e7).clip(lower=0))
    out["s_n_24h"] = _rolling_count(df, "src", 86400)
    # receiver side
    out["d_n_in"] = g_d.cumcount() + 1
    out["d_sum_in"] = np.log1p(amt.groupby(df["dst"]).cumsum())
    out["d_distinct_src"] = _first_flag(df, ["dst", "src"]).groupby(df["dst"]).cumsum()
    out["d_gap"] = np.log1p(g_d["ts"].diff().fillna(1e7).clip(lower=0))
    out["d_n_24h"] = _rolling_count(df, "dst", 86400)
    # pass-through and round trip, from the past only
    cum_in_s = _prior(amt, df["dst"], df["src"], df)          # inflow already received by the sender
    out["s_in_before"] = np.log1p(cum_in_s)
    out["s_pass"] = (amt.groupby(df["src"]).cumsum() / np.maximum(cum_in_s, 1.0)).clip(upper=5)
    out["pair_n"] = df.groupby(["src", "dst"], sort=False).cumcount() + 1
    out["reverse_seen"] = _reverse_seen(df)
    global NAMES
    NAMES = list(out.columns)
    return out.astype("float32")


def _rolling_count(df: pd.DataFrame, key: str, window: int) -> pd.Series:
    """Edges by `key` in the trailing window (inclusive), via a per-key two-pointer on sorted ts."""
    ts = df["ts"].to_numpy()
    k = df[key].to_numpy()
    res = np.ones(len(df), dtype="int32")
    order = np.argsort(k, kind="stable")
    ks, tss = k[order], ts[order]
    bounds = np.flatnonzero(np.diff(ks)) + 1
    starts = np.concatenate([[0], bounds]); ends = np.concatenate([bounds, [len(ks)]])
    for a, b in zip(starts, ends):
        t = tss[a:b]
        res[order[a:b]] = np.arange(1, b - a + 1) - np.searchsorted(t, t - window, side="left")
    return pd.Series(res, index=df.index)


def _prior(amt: pd.Series, recv_key: pd.Series, lookup_key: pd.Series, df: pd.DataFrame) -> np.ndarray:
    """For each edge, the total amount the edge's `lookup_key` account (its sender) had received strictly before it."""
    ts = df["ts"].to_numpy()
    n = len(df)
    # inflow events: (account=dst, time, amount); query: (account=src, time)
    ev_acc, ev_ts, ev_amt = df["dst"].to_numpy(), ts, amt.to_numpy()
    o = np.lexsort((ev_ts, ev_acc))
    acc_s, ts_s = ev_acc[o], ev_ts[o]
    cs = np.cumsum(ev_amt[o])
    q_acc, q_ts = lookup_key.to_numpy(), ts
    key_e = acc_s.astype("int64") * (1 << 33) + ts_s
    key_q = q_acc.astype("int64") * (1 << 33) + q_ts
    idx = np.searchsorted(key_e, key_q, side="left")        # events of that account with time < query time
    base = np.searchsorted(acc_s, q_acc, side="left")
    tot = np.where(idx > 0, cs[np.maximum(idx - 1, 0)], 0.0)
    off = np.where(base > 0, cs[np.maximum(base - 1, 0)], 0.0)
    return np.where(idx > base, tot - off, 0.0)


def _reverse_seen(df: pd.DataFrame) -> pd.Series:
    """1 when dst->src happened earlier (round trip / back-and-forth)."""
    a, b, ts = df["src"].to_numpy().astype("int64"), df["dst"].to_numpy().astype("int64"), df["ts"].to_numpy()
    fwd = a * (1 << 31) + b
    rev = b * (1 << 31) + a
    first = pd.Series(ts).groupby(fwd).transform("min").to_numpy()   # earliest time each directed pair appears
    earliest = pd.Series(first, index=fwd).groupby(level=0).first()
    rt = pd.Series(rev).map(earliest).fillna(np.iinfo("int64").max).to_numpy()
    return pd.Series((rt < ts).astype("int8"), index=df.index)
