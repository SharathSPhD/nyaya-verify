"""Agents and the ledger. The ledger is duck-type compatible with finsynth's Ledger so finsynth's quality gates,
oracle and agent-output faults run on twin data unchanged (ABM_CONTRACT.md)."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta

EPOCH = datetime(2026, 1, 1)
THRESHOLD = 10000.0
SOURCE = "abm-twin"


def ts(day: float) -> str:
    return (EPOCH + timedelta(days=day)).strftime("%Y-%m-%dT%H:%M:%S")


def fake_iban(n: int) -> str:
    return f"XX00SYNT{n:012d}"


@dataclass
class Person:
    pid: str
    country: str
    first: str
    last: str
    dob: str
    income: float                 # monthly
    account: str = ""
    bank: str = ""
    employer: str | None = None   # business id
    contacts: list = field(default_factory=list)
    card: str | None = None
    device: str | None = None
    role: str = "civilian"        # civilian | mule | org_member | landlord | migrant
    org: str | None = None


@dataclass
class Business:
    bid: str
    country: str
    name: str
    sector: str
    revenue: float                # monthly
    cash_share: float
    account: str = ""
    bank: str = ""
    shell: bool = False
    owner_pid: str | None = None
    org: str | None = None


@dataclass
class Org:
    oid: str
    country: str
    members: list
    typologies: list
    sophistication: float         # 0..1: more jitter, deeper layering, more hub use


@dataclass
class Ledger:
    customers: list = field(default_factory=list)
    accounts: list = field(default_factory=list)
    txns: list = field(default_factory=list)
    schemes: list = field(default_factory=list)
    _n: int = 0

    def add(self, day: float, src: str, dst: str, amount: float, fmt: str = "wire", **lab) -> str:
        self._n += 1
        tid = f"T{self._n:08d}"
        self.txns.append({"txn_id": tid, "ts": ts(day), "src_account": src, "dst_account": dst,
                          "amount": round(amount, 2), "currency": "EUR", "payment_format": fmt,
                          "label": 0, "scheme_id": "", "typology": "", "decoy_type": "", **lab})
        return tid


def lognormal(rng, median: float, sigma: float) -> float:
    return math.exp(rng.gauss(math.log(max(median, 1e-6)), sigma))
