"""Loaders for EXTERNAL benchmark datasets (never bundled; licences in dataset/docs/PUBLIC_DATA.md).

SAML-D (CC BY-NC-SA 4.0, non-commercial) and PaySim are read from a local path the user downloaded; this
module only parses them into regtech types. Run `scripts/regtech_external.py`.
"""
from __future__ import annotations

import csv
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from .aml import Txn

_SAMLD_FMT = {"Cash Deposit": "cash_deposit", "Cash Withdrawal": "cash_withdrawal"}


def load_samld(path: str | Path, limit: int = 300_000, skip: int = 0):
    """First `limit` rows after `skip`. Returns (txns, risky accounts, laundering type per txn id, labels)."""
    txns, risky, ltype = [], set(), {}
    with open(path, newline="") as f:
        for n, r in enumerate(csv.DictReader(f)):
            if n < skip:
                continue
            if n >= skip + limit:
                break
            tid = f"S{n}"
            txns.append(Txn(tid, datetime.fromisoformat(f"{r['Date']}T{r['Time']}"), r["Sender_account"],
                            r["Receiver_account"], float(r["Amount"]), _SAMLD_FMT.get(r["Payment_type"], "wire")))
            if r["Is_laundering"] == "1":
                risky.update((r["Sender_account"], r["Receiver_account"]))
                ltype[tid] = r["Laundering_type"]
    return txns, risky, ltype


def paysim_rows(path: str | Path, limit: int | None = None, fraud_keep: bool = True):
    """Yield (features, label). PaySim has no device/geo, so features are amount/balance/type based."""
    with open(path, newline="") as f:
        for n, r in enumerate(csv.DictReader(f)):
            if limit and n >= limit:
                break
            amt = float(r["amount"])
            ob, nb = float(r["oldbalanceOrg"]), float(r["newbalanceOrig"])
            od, nd = float(r["oldbalanceDest"]), float(r["newbalanceDest"])
            feats = {"amount": amt, "step_hour": float(int(r["step"]) % 24),
                     "t_transfer": float(r["type"] == "TRANSFER"), "t_cashout": float(r["type"] == "CASH_OUT"),
                     "t_payment": float(r["type"] == "PAYMENT"), "t_cashin": float(r["type"] == "CASH_IN"),
                     "drain": float(ob > 0 and abs(ob - amt) < 0.01 and nb == 0),
                     "orig_delta_err": (ob - amt) - nb, "dest_delta_err": (od + amt) - nd,
                     "dest_new": float(od == 0 and nd == 0), "amount_vs_balance": amt / ob if ob else 0.0}
            yield feats, int(r["isFraud"])
