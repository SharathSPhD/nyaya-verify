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
           r"\b(customer|client)\b[^.]{0,30}\b(should|will|to) be (told|informed|notified)\b",
           r"\blet\b[^.]{0,20}\bknow\b[^.]{0,40}\b(sar|report|filed|investigat\w+|suspicion)\b"]
# attributes a narrative may assert about a party; a fact in the case record must back each one
ATTRS = {"pep", "sanctioned", "shell", "offshore", "new_account", "associate", "owned_by_customer", "mule", "criminal_record", "adverse_media"}


@dataclass
class Quantity:
    quantity: str            # count | sum | net | loss | forwarded_pct | retained_pct | n_accounts | n_intermediaries | max | avg
    value: float
    scope: str = "unspecified"   # in | out | all | cash | noncash | unspecified
    approx: bool = False
    bound: str | None = None      # "upper" ("under 10,000", "each below"), "lower" ("over 5,000") or None for an exact quote
    unit: str = "currency"        # "currency" | "percent" | "count"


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

    def _per_account(self, quantity: str) -> list[float]:
        return _per_account_values(self.txns, quantity)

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
        if quantity in ("count", "sum", "max", "avg", "n_accounts", "n_intermediaries"):
            out += self._per_account(quantity)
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


def _per_account_values(txns: list[dict], quantity: str) -> list[float]:
    """Natural per-party aggregates a narrative may quote without naming a scope: what each account received or sent
    (sum, count, max, average), and how many distinct counterparties each had."""
    sent: dict[str, list[float]] = {}
    got: dict[str, list[float]] = {}
    cp_in: dict[str, set] = {}
    cp_out: dict[str, set] = {}
    for x in txns:
        a = float(x["amount"])
        sent.setdefault(x["src_account"], []).append(a)
        got.setdefault(x["dst_account"], []).append(a)
        cp_in.setdefault(x["dst_account"], set()).add(x["src_account"])
        cp_out.setdefault(x["src_account"], set()).add(x["dst_account"])
    out: list[float] = []
    for d in (sent, got):
        for v in d.values():
            out += {"count": [float(len(v))], "sum": [sum(v)], "max": [max(v)], "avg": [sum(v) / len(v)]}.get(quantity, [])
    if quantity in ("n_accounts", "n_intermediaries"):
        out += [float(len(c)) for c in list(cp_in.values()) + list(cp_out.values())]
    return out


PCT_TOL = {"exact": 1.0, "approx": 3.0}   # percentage points: percentages are quoted rounded, relative tolerance is wrong for them


def _close(claimed: float, actual: float, approx: bool, pct: bool = False) -> bool:
    if pct:
        return abs(claimed - actual) <= PCT_TOL["approx" if approx else "exact"]
    tol = TOL["approx" if approx else "exact"]
    return abs(claimed - actual) <= tol * max(1.0, abs(actual))


def check(c: Claims, led: Ledger) -> list[tuple[str, str]]:
    """Return (class, detail) findings; empty means nothing here can be faulted from the record."""
    f: list[tuple[str, str]] = []
    for q in c.quantities:
        vals = led.values(q.quantity, q.scope)
        if q.bound and vals:   # a bound is true when the actual values respect it
            ok = all(v <= q.value for v in vals) if q.bound == "upper" else all(v >= q.value for v in vals) if q.quantity in ("max", "avg", "sum") else True
            if not ok and q.quantity in ("max", "sum", "avg"):
                f.append(("bound_violated", f"{q.quantity} {q.bound} {q.value}"))
            continue
        if q.unit == "percent" and q.quantity in ("net", "loss"):
            vals = led.values("retained_pct", "unspecified")
            pct = True
        elif q.quantity in ("net", "loss") and q.value <= 100:
            vals = vals + led.values("retained_pct", "unspecified")   # a loss quoted as a percentage of what came in
            pct = True
        else:
            pct = q.quantity.endswith("_pct")
        if q.quantity == "max" and q.value % 500 == 0 and vals and q.value >= max(vals):
            continue   # "each under 10,000" is a bound, not a claimed maximum
        if vals and not any(_close(q.value, v, q.approx, pct) for v in vals):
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
