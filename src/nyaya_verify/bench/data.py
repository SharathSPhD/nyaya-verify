"""Edge tables: one row per transaction, columns common to the twin and SAML-D so models can be moved between them."""
from __future__ import annotations

import numpy as np
import pandas as pd

FMTS = ["cash_deposit", "cash_withdrawal", "cross_border", "domestic_transfer", "card", "other"]
_SAMLD_FMT = {"Cash Deposit": "cash_deposit", "Cash Withdrawal": "cash_withdrawal", "Cross-border": "cross_border",
              "Credit card": "card", "Debit card": "card", "ACH": "domestic_transfer", "Cheque": "domestic_transfer"}
_TWIN_FMT = {"cash_deposit": "cash_deposit", "cash_withdrawal": "cash_withdrawal", "wire": "cross_border",
             "ACH": "domestic_transfer", "DD": "domestic_transfer", "card_purchase": "card"}
COLS = ["ts", "src", "dst", "amount", "fmt", "cross", "label"]


def _codes(src: pd.Series, dst: pd.Series):
    codes, _ = pd.factorize(pd.concat([src, dst], ignore_index=True))
    return codes[: len(src)], codes[len(src):]


def load_samld(path, nrows: int | None = None) -> pd.DataFrame:
    """SAML-D (CC BY-NC-SA 4.0): read from a local path; never bundled or redistributed."""
    raw = pd.read_csv(path, nrows=nrows)
    ts = pd.to_datetime(raw["Date"] + " " + raw["Time"]).astype("int64") // 10**9
    s, d = _codes(raw["Sender_account"], raw["Receiver_account"])
    fmt = raw["Payment_type"].map(_SAMLD_FMT).fillna("other")
    df = pd.DataFrame({"ts": ts.astype("int64"), "src": s, "dst": d, "amount": raw["Amount"].astype(float),
                       "fmt": fmt.map({f: i for i, f in enumerate(FMTS)}).astype("int8"),
                       "cross": (raw["Sender_bank_location"] != raw["Receiver_bank_location"]).astype("int8"),
                       "label": raw["Is_laundering"].astype("int8")})
    return df.sort_values("ts", kind="stable").reset_index(drop=True)


def from_twin_txns(txns: list[dict]) -> pd.DataFrame:
    """Twin ledger rows (World.led.txns or a release's transactions) -> edge table. Labels come from the generator."""
    df0 = pd.DataFrame(txns)
    ts = pd.to_datetime(df0["ts"]).astype("int64") // 10**9
    s, d = _codes(df0["src_account"], df0["dst_account"])
    fmt = df0["payment_format"].map(_TWIN_FMT).fillna("other")
    cross = (df0["src_country"] != df0["dst_country"]).astype("int8") if "src_country" in df0 else 0
    df = pd.DataFrame({"ts": ts.astype("int64"), "src": s, "dst": d, "amount": df0["amount"].astype(float),
                       "fmt": fmt.map({f: i for i, f in enumerate(FMTS)}).astype("int8"), "cross": cross,
                       "label": df0["label"].astype("int8")})
    return df.sort_values("ts", kind="stable").reset_index(drop=True)


def twin_world(size: str = "small", seed: int = 7, **over) -> pd.DataFrame:
    from fintwin.release import build, config_for
    return from_twin_txns(build(config_for(size, seed, **over)).led.txns)


def temporal_split(df: pd.DataFrame, fracs=(0.6, 0.2, 0.2)):
    n = len(df)
    a, b = int(fracs[0] * n), int((fracs[0] + fracs[1]) * n)
    return df.iloc[:a], df.iloc[a:b], df.iloc[b:]
