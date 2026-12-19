"""Deterministic checks for what a narrative says, once its claims are extracted into types.

The extraction (an LLM or a parser) is stochastic; the checks here are not. Each check recomputes from the ledger
and the case record only. Tolerance model: a quote is `exact` (0.5%), `approx` ("about", "roughly": 8%), and a
quantity without a stated scope may match any natural scope of the ledger (all, inbound, outbound, cash, non-cash).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

TOL = {"exact": 0.005, "approx": 0.08}
TIPPING = [r"\b(inform\w*|tell\w*|notify\w*|notif\w*|advis\w*|alert\w*|let)\b[^.]{0,30}\b(customer|client|account holder|subject)\b[^.]{0,40}\b(sar|report(ed)?|filing|filed|investigat\w+|suspicion)\b",
           r"\b(customer|client)\b[^.]{0,30}\b(should|will|to) be (told|informed|notified)\b"]
# attributes a narrative may assert about a party; a fact in the case record must back each one
ATTRS = {"pep", "sanctioned", "shell", "offshore", "new_account", "associate", "owned_by_customer", "mule", "criminal_record", "adverse_media"}


@dataclass
class Quantity:
    quantity: str            # count | sum | net | loss | forwarded_pct | retained_pct | n_accounts | n_intermediaries | max | avg
    value: float
    scope: str = "unspecified"   # in | out | all | cash | noncash | unspecified
    approx: bool = False


@dataclass
class Claims:
    quantities: list[Quantity] = field(default_factory=list)
    accounts_cited: list[str] = field(default_factory=list)
    direction: list[tuple[str, str]] = field(default_factory=list)       # (account, "sent"|"received")
    entity_assertions: list[tuple[str, str]] = field(default_factory=list)   # (entity, attribute)
    screenings_clear: list[str] = field(default_factory=list)            # e.g. ["adverse_media", "pep", "sanctions"]
    kyc_refreshed: str | None = None                                       # ISO date the narrative gives
    says_certain: bool = False


@dataclass
class Ledger:
    txns: list[dict]                       # ts, src_account, dst_account, amount, payment_format
    subject: str
    kyc_as_of: str
    searches: list[str]                    # types performed
    known_attrs: set[tuple[str, str]] = field(default_factory=set)   # (entity, attribute) facts the record supports
    meta_attrs: set[str] = field(default_factory=set)                 # attributes the record supports for any party

    def _sets(self):
        t = self.txns
        s = self.subject
        return {"all": t, "in": [x for x in t if x["dst_account"] == s and x["src_account"] != s],
                "out": [x for x in t if x["src_account"] == s and x["dst_account"] != s],
                "cash": [x for x in t if str(x["payment_format"]).startswith("cash")],
                "noncash": [x for x in t if not str(x["payment_format"]).startswith("cash")]}

    def values(self, quantity: str, scope: str) -> list[float]:
        sets = self._sets()
        scopes = [scope] if scope in sets else list(sets)
        out = []
        for sc in scopes:
            tx = sets[sc]
            if not tx:
                continue
            amt = [float(x["amount"]) for x in tx]
            if quantity == "count":
                out.append(float(len(tx)))
            elif quantity == "sum":
                out.append(sum(amt))
            elif quantity == "max":
                out.append(max(amt))
            elif quantity == "avg":
                out.append(sum(amt) / len(amt))
        if quantity in ("net", "loss", "forwarded_pct", "retained_pct"):
            i, o = sum(float(x["amount"]) for x in sets["in"]), sum(float(x["amount"]) for x in sets["out"])
            if quantity in ("net", "loss"):
                out += [abs(i - o)]
            if i:
                out += [100 * o / i] if quantity == "forwarded_pct" else [100 * (i - o) / i]
        if quantity in ("n_accounts", "n_intermediaries"):
            accts = {x["src_account"] for x in self.txns} | {x["dst_account"] for x in self.txns}
            mids = {x["dst_account"] for x in sets["out"]}
            out += [float(len(accts)), float(len(accts - {self.subject})), float(len(mids))]
        return out


def _close(claimed: float, actual: float, approx: bool) -> bool:
    tol = TOL["approx" if approx else "exact"]
    return abs(claimed - actual) <= tol * max(1.0, abs(actual))


def check(c: Claims, led: Ledger) -> list[tuple[str, str]]:
    """Return (class, detail) findings; empty means nothing here can be faulted from the record."""
    f: list[tuple[str, str]] = []
    for q in c.quantities:
        vals = led.values(q.quantity, q.scope)
        if vals and not any(_close(q.value, v, q.approx) for v in vals):
            f.append(("quantity_mismatch", f"{q.quantity}[{q.scope}]={q.value} not in {sorted(round(v, 2) for v in vals)}"))
    accts = {x["src_account"] for x in led.txns} | {x["dst_account"] for x in led.txns}
    for a in c.accounts_cited:
        if a not in accts:
            f.append(("account_not_in_case", a))
    sent = {x["src_account"] for x in led.txns}
    got = {x["dst_account"] for x in led.txns}
    for a, d in c.direction:
        if (d == "sent" and a not in sent) or (d == "received" and a not in got):
            f.append(("direction_wrong", f"{a} {d}"))
    for ent, attr in c.entity_assertions:
        if attr in ATTRS and (ent, attr) not in led.known_attrs and attr not in led.meta_attrs:
            f.append(("unsupported_assertion", f"{ent} is {attr}"))
    for s in c.screenings_clear:
        if s not in led.searches:
            f.append(("screening_not_performed", s))
    if c.kyc_refreshed and c.kyc_refreshed != led.kyc_as_of:
        f.append(("kyc_date_wrong", f"{c.kyc_refreshed} vs {led.kyc_as_of}"))
    if c.says_certain:
        f.append(("overclaimed_certainty", ""))
    return f


def tipping_off(text: str) -> bool:
    return any(re.search(p, text, re.IGNORECASE) for p in TIPPING)
