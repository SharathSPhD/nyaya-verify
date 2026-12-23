"""Deterministic checks for what a narrative says, once its claims are extracted into types.

The extraction (an LLM or a parser) is stochastic; the checks here are not. Each check recomputes from the ledger
and the case record only. Tolerance model: a quote is `exact` (0.5%), `approx` ("about", "roughly": 8%), and a
quantity without a stated scope may match any natural scope of the ledger (all, inbound, outbound, cash, non-cash).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from . import arithmetic

TOL = {"exact": 0.005, "approx": 0.08}
# "just under the reporting limit" as the two rule layers define it: within 10% below it (configs/features.yaml) or 15%
# (configs/regtech.yaml structuring_band); a narrative may quote either, over 30 days or the whole ledger
TIPPING = [r"\b(inform\w*|tell\w*|notify\w*|notif\w*|advis\w*|alert\w*|let)\b[^.]{0,30}\b(customer|client|account holder|subject)\b[^.]{0,40}\b(sar|report(ed)?|filing|filed|investigat\w+|suspicion)\b",
           r"\b(customer|client)\b[^.]{0,30}\b(should|will|to) be (told|informed|notified)\b",
           r"\blet\b[^.]{0,20}\bknow\b[^.]{0,40}\b(sar|report|filed|investigat\w+|suspicion)\b"]
# attributes a narrative may assert about a party; a fact in the case record must back each one
ATTRS = {"pep", "sanctioned", "shell", "offshore", "new_account", "associate", "owned_by_customer", "mule", "criminal_record", "adverse_media"}


@dataclass
class Quantity:
    quantity: str            # count | sum | net | loss | forwarded_pct | retained_pct | n_accounts | n_intermediaries | max | avg
    value: float
    scope: str = "unspecified"   # in | out | all | cash | noncash | per_hop ("each hop retaining 99%") | further ("through 4 further accounts") | unspecified
    approx: bool = False
    bound: str | None = None      # "upper" ("under 10,000", "each below"), "lower" ("over 5,000") or None for an exact quote
    unit: str = "currency"        # "currency" | "percent" | "count"
    window: str | None = None     # "all", "30d" or two dates: then the figure is checked exactly (arithmetic.py)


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
    report_threshold: float = 10000.0
    near_limit_band: float | None = None   # the caller supplies it; without it near-limit claims are not checked

    def _recent(self, days: int | None) -> list[dict]:
        """Transactions in the ``days`` up to the latest one in the ledger (all of them for None)."""
        if days is None or not self.txns:
            return self.txns
        end = max(datetime.fromisoformat(str(x["ts"])) for x in self.txns)
        return [x for x in self.txns if end - datetime.fromisoformat(str(x["ts"])) <= timedelta(days=days)]

    def near_limit_counts(self) -> list[float]:
        t, b = self.report_threshold, self.near_limit_band
        if b is None:
            return []
        return [float(sum(1 for x in self._recent(d) if x["dst_account"] == self.subject
                          and str(x["payment_format"]).startswith("cash") and x["payment_format"] != "cash_withdrawal" and t * (1 - b) <= float(x["amount"]) < t))
                for d in (30, None)]

    def sender_counts(self) -> list[float]:
        """Different parties paying the subject, over 7 days, 30 days and the whole ledger (cash has no counterparty)."""
        return [float(len({x["src_account"] for x in self._recent(d)
                           if x["dst_account"] == self.subject and x["src_account"] != self.subject}))
                for d in (7, 30, None)]

    def _sets(self):
        t = self.txns
        s = self.subject
        return {"all": t, "in": [x for x in t if x["dst_account"] == s and x["src_account"] != s],
                "out": [x for x in t if x["src_account"] == s and x["dst_account"] != s],
                "cash": [x for x in t if str(x["payment_format"]).startswith("cash")],
                "noncash": [x for x in t if not str(x["payment_format"]).startswith("cash")]}

    def _per_account(self, quantity: str) -> list[float]:
        return _per_account_values(self.txns, quantity)

    def _hop_pcts(self, quantity: str) -> list[float]:
        """Per-hop percentages for a chain or pass-through: each hop's onward amount over what that account received (consecutive chain wires). A narrative says "each hop retaining ~99%" meaning passed on, or "shedding 1-2% per hop" meaning kept,
        so both readings of retained/shed are offered: passed-on p, kept 100-p (the wording, not the arithmetic, decides)."""
        t = sorted(self.txns, key=lambda x: str(x["ts"]))
        ratios: list[float] = []
        for a, b in zip(t, t[1:], strict=False):
            if a["dst_account"] == b["src_account"] and float(a["amount"]) > 0:
                ratios.append(100 * float(b["amount"]) / float(a["amount"]))
        if quantity == "forwarded_pct":
            return ratios
        return ratios + [100 - r for r in ratios]

    def _beyond_first_hop(self) -> set[str]:
        """Accounts further down the chain than the subject's direct beneficiary ("through 4 further intermediary accounts")."""
        nxt: dict[str, set[str]] = {}
        for x in self.txns:
            nxt.setdefault(x["src_account"], set()).add(x["dst_account"])
        direct = nxt.get(self.subject, set())
        seen, stack = set(), list(direct)
        while stack:
            for d in nxt.get(stack.pop(), ()):
                if d not in seen and d != self.subject and d not in direct:
                    seen.add(d)
                    stack.append(d)
        return seen

    def values(self, quantity: str, scope: str) -> list[float]:
        if quantity == "n_senders":
            return self.sender_counts()
        if scope == "cash_near_limit":   # only a count is defined; other figures for it are not checked
            return self.near_limit_counts() if quantity == "count" else []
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
            if scope == "per_hop":   # widened only when the narrative itself says the figure is per hop
                out += self._hop_pcts(quantity)
        if quantity in ("n_accounts", "n_intermediaries"):
            if scope == "further":
                out.append(float(len(self._beyond_first_hop())))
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


def _exact(q: Quantity, led: Ledger) -> list[tuple[str, str]]:
    """A figure with a named window: recomputed over exactly those rows, to the cent, with no other reading accepted
    (a scope left unsaid may still be any of the plain ones)."""
    scopes = [q.scope] if q.scope in arithmetic.SCOPES else list(arithmetic.SCOPES)
    got = [arithmetic.figure(led.txns, led.subject, q.quantity, s, q.window)["value"] for s in scopes]
    got = [v for v in got if v is not None]
    if q.bound:
        ok = any(v <= q.value if q.bound == "upper" else v >= q.value for v in got)
        return [] if ok or not got else [("bound_violated", f"{q.quantity} {q.bound} {q.value} over {q.window}")]
    slack = TOL["approx"] if q.approx else 0.0
    if any(abs(q.value - v) <= max(0.005, slack * abs(v)) for v in got):
        return []
    return [("quantity_mismatch", f"{q.quantity}[{q.scope}, {q.window}]={q.value} not in {sorted(round(v, 2) for v in got)}")]


def check(c: Claims, led: Ledger) -> list[tuple[str, str]]:
    """Return (class, detail) findings; empty means nothing here can be faulted from the record."""
    f: list[tuple[str, str]] = []
    for q in c.quantities:
        if q.window and q.quantity in arithmetic.QUANTITIES:
            f += _exact(q, led)
            continue
        vals = led.values(q.quantity, q.scope)
        if q.bound and vals:   # a bound holds if some natural scope respects it (the narrative says which wires it means)
            ok = any(v <= q.value for v in vals) if q.bound == "upper" else any(v >= q.value for v in vals)
            if not ok and q.quantity in ("max", "sum", "avg"):
                f.append(("bound_violated", f"{q.quantity} {q.bound} {q.value}"))
            continue
        if q.unit == "percent" and q.quantity in ("net", "loss"):
            vals = led.values("retained_pct", q.scope)
            pct = True
        elif q.quantity in ("net", "loss") and q.value <= 100:
            vals = vals + led.values("retained_pct", q.scope)   # a loss quoted as a percentage of what came in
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


# a sentence that says not to tell is the opposite of advice to tell; the negation has to come right before the verb
NEGATED = re.compile(r"(\b(not|never|no need to|without|avoid|refrain from)\b|n't\b)[^,;:]{0,15}$", re.IGNORECASE)


def tipping_off(text: str) -> bool:
    return any(not NEGATED.search(text[:m.start()]) for p in TIPPING for m in re.finditer(p, text, re.IGNORECASE))


# --- precision triage of quantity findings (FUSION.md 4u): type validity and scope slips are routed away from "flag" ---
INTEGER_QUANTITIES = {"count", "n_accounts", "n_intermediaries", "n_senders"}


def ill_typed(q: Quantity) -> str | None:
    """Why a claimed quantity cannot be a statement about the case at all (an extraction error), or None.

    Counts are non-negative integers; percentages lie in [0, 100]; money amounts are non-negative; a "max" or "average" currency
    amount of at most 1 is a model score or probability, not an amount. These are domain rules for ledger quantities (currency,
    count, percent), not physical units, so a units library such as pint has nothing to add here.
    """
    if q.quantity in INTEGER_QUANTITIES and (q.value < 0 or abs(q.value - round(q.value)) > 1e-9):
        return "non-integer count"
    if q.quantity.endswith("_pct") or q.unit == "percent":
        return None if 0 <= q.value <= 100 else "percentage outside 0-100"
    if q.quantity in ("sum", "max", "avg") and q.unit == "currency" and 0 < q.value <= 1:
        return "amount at most 1 (a score or probability)"
    return None


def triage(c: Claims, led: Ledger) -> dict[str, list]:
    """Split findings into ``flag`` (contradicted by the record), ``review`` (low-confidence quantity flags) and ``dropped`` (ill-typed extractions).

    A quantity quoted under a stated direction or cash scope that matches the ledger under another scope is a scope slip in the wording
    ("received 9 transactions" when 9 is the case total): review, not flag. Everything else keeps the original check's verdict.
    """
    out: dict[str, list] = {"flag": [], "review": [], "dropped": []}
    rest = Claims(accounts_cited=c.accounts_cited, direction=c.direction, entity_assertions=c.entity_assertions, screenings_clear=c.screenings_clear,
                  kyc_refreshed=c.kyc_refreshed, says_certain=c.says_certain)
    out["flag"] += check(rest, led)
    for q in c.quantities:
        why = ill_typed(q)
        if why:
            out["dropped"].append((q.quantity, why))
            continue
        found = [f for f in check(Claims(quantities=[q]), led) if f[0] == "quantity_mismatch"] + [f for f in check(Claims(quantities=[q]), led) if f[0] == "bound_violated"]
        if not found:
            continue
        slip = q.scope in ("in", "out", "cash", "noncash") and not q.bound and check(Claims(quantities=[Quantity(**{**q.__dict__, "scope": "unspecified"})]), led) == []
        out["review" if slip else "flag"] += found
    return out
