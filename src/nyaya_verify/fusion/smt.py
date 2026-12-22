"""Ledger obligations discharged by an SMT solver (z3), with counterexample transactions as the explanation.

Why SMT here: a narrative claim such as "each wire was between 47 and 386", "within 48 hours" or "every 3 to 6 days" is
a universally quantified statement over the case's transactions. Exact rational arithmetic (no float rounding) decides it,
and a refuted claim comes back with the violating transactions, so the finding is reproducible and auditable.
`discharge_*` results are cross-checked against a plain-Python evaluator in tests (differential test).
The claims here are typed inputs: where they come from (an agent's typed output or an extraction step) is outside this module.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from fractions import Fraction
from itertools import pairwise

import z3

from ..core.ledger import is_inflow, is_outflow

HOURS = 3600
DAYS = 86400


@dataclass
class TemporalClaims:
    each_between: list[tuple[float, float]] = field(default_factory=list)       # every wire's amount lies in [lo, hi]
    within_hours: list[float] = field(default_factory=list)                       # the whole activity spans at most X hours
    gap_days: list[tuple[float, float]] = field(default_factory=list)            # every gap between consecutive txns lies in [a, b] days
    forward_after_receive: bool = False                                           # every outbound is later than the inbound it forwards
    forward_lag_hours: list[float] = field(default_factory=list)                  # each outbound follows the latest earlier inbound within X hours (a per-hop lag, not the whole span)


@dataclass
class Violation:
    kind: str
    claim: str
    txn_ids: tuple[str, ...]


def _sec(ts: str) -> int:
    return int(datetime.fromisoformat(ts).timestamp())


def _q(x) -> z3.ArithRef:
    f = Fraction(str(x))
    return z3.RealVal(f"{f.numerator}/{f.denominator}")


def _holds(solver: z3.Solver, formula: z3.BoolRef) -> bool:
    solver.push()
    solver.add(z3.Not(formula))
    unsat = solver.check() == z3.unsat       # claim is entailed iff its negation is unsatisfiable
    solver.pop()
    return unsat


def discharge(claims: TemporalClaims, txns: list[dict], subject: str | None = None, slack: float = 0.005) -> list[Violation]:
    """Return the refuted claims, each with its counterexample transactions. Empty list = every claim was proved.
    `slack` is the relative tolerance on numeric bounds (a quoted bound is rounded)."""
    s = z3.Solver()
    out: list[Violation] = []
    tx = sorted(txns, key=lambda t: t["ts"])
    for lo, hi in claims.each_between:
        bad = []
        for t in tx:
            a = _q(t["amount"])
            if not _holds(s, z3.And(a >= _q(lo) * _q(1 - slack), a <= _q(hi) * _q(1 + slack))):
                bad.append(t["txn_id"])
        if bad:
            out.append(Violation("range", f"each between {lo} and {hi}", tuple(bad)))
    for h in claims.within_hours:
        if len(tx) >= 2:
            span = z3.IntVal(_sec(tx[-1]["ts"]) - _sec(tx[0]["ts"]))
            if not _holds(s, span <= z3.IntVal(int(h * HOURS * (1 + slack)) + 0)):
                out.append(Violation("span", f"within {h} hours", (tx[0]["txn_id"], tx[-1]["txn_id"])))
    for a, b in claims.gap_days:
        bad = []
        for x, y in pairwise(tx):
            g = z3.IntVal(_sec(y["ts"]) - _sec(x["ts"]))
            if not _holds(s, z3.And(g >= z3.IntVal(int(a * DAYS)) - DAYS // 2, g <= z3.IntVal(int(b * DAYS)) + DAYS // 2)):
                bad.append(y["txn_id"])
        if bad:
            out.append(Violation("gap", f"every {a}-{b} days", tuple(bad)))
    if claims.forward_after_receive and subject:
        ins = [t for t in tx if _inflow(t, subject)]
        outs = [t for t in tx if _outflow(t, subject)]
        bad = []
        for i, o in zip(ins, outs):    # pairwise in time order: k-th forward follows k-th receipt
            if not _holds(s, z3.IntVal(_sec(o["ts"])) >= z3.IntVal(_sec(i["ts"]))):
                bad.append(o["txn_id"])
        if bad:
            out.append(Violation("order", "each forward after its receipt", tuple(bad)))
    for h in claims.forward_lag_hours:
        if subject:
            bad = _lag_violations(tx, subject, h, slack, lambda lag, lim: _holds(s, z3.IntVal(lag) <= z3.IntVal(lim)))
            if bad:
                out.append(Violation("lag", f"each forward within {h} hours of its receipt", tuple(bad)))
    return out


def _inflow(t: dict, subject: str) -> bool:
    return is_inflow(t.get("payment_format", ""), t["dst_account"], subject)


def _outflow(t: dict, subject: str) -> bool:
    return is_outflow(t.get("payment_format", ""), t["src_account"], subject)


def _lag_violations(tx: list[dict], subject: str, h: float, slack: float, ok) -> list[str]:
    """Outbound wires of the subject whose latest earlier inbound is more than h hours before them (outbounds with no earlier inbound are left to forward_after_receive)."""
    bad = []
    for o in (t for t in tx if _outflow(t, subject)):
        prior = [i for i in tx if _inflow(i, subject) and _sec(i["ts"]) <= _sec(o["ts"])]
        if prior and not ok(_sec(o["ts"]) - _sec(prior[-1]["ts"]), int(h * HOURS * (1 + slack))):
            bad.append(o["txn_id"])
    return bad


def discharge_python(claims: TemporalClaims, txns: list[dict], subject: str | None = None, slack: float = 0.005) -> list[Violation]:
    """Reference evaluator for the differential test; no solver."""
    tx = sorted(txns, key=lambda t: t["ts"])
    out: list[Violation] = []
    for lo, hi in claims.each_between:
        bad = [t["txn_id"] for t in tx if not (Fraction(str(t["amount"])) >= Fraction(str(lo)) * Fraction(str(1 - slack))
                                               and Fraction(str(t["amount"])) <= Fraction(str(hi)) * Fraction(str(1 + slack)))]
        if bad:
            out.append(Violation("range", f"each between {lo} and {hi}", tuple(bad)))
    for h in claims.within_hours:
        if len(tx) >= 2 and _sec(tx[-1]["ts"]) - _sec(tx[0]["ts"]) > int(h * HOURS * (1 + slack)):
            out.append(Violation("span", f"within {h} hours", (tx[0]["txn_id"], tx[-1]["txn_id"])))
    for a, b in claims.gap_days:
        bad = [y["txn_id"] for x, y in pairwise(tx)
               if not (int(a * DAYS) - DAYS // 2 <= _sec(y["ts"]) - _sec(x["ts"]) <= int(b * DAYS) + DAYS // 2)]
        if bad:
            out.append(Violation("gap", f"every {a}-{b} days", tuple(bad)))
    if claims.forward_after_receive and subject:
        ins = [t for t in tx if _inflow(t, subject)]
        outs = [t for t in tx if _outflow(t, subject)]
        bad = [o["txn_id"] for i, o in zip(ins, outs) if _sec(o["ts"]) < _sec(i["ts"])]
        if bad:
            out.append(Violation("order", "each forward after its receipt", tuple(bad)))
    for h in claims.forward_lag_hours:
        if subject:
            bad = _lag_violations(tx, subject, h, slack, lambda lag, lim: lag <= lim)
            if bad:
                out.append(Violation("lag", f"each forward within {h} hours of its receipt", tuple(bad)))
    return out
