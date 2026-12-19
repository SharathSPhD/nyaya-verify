"""Adaptive criminals: organisations choose an evasion style per epoch from what a transaction monitor caught in earlier epochs.

Loop (per epoch of E days): each scheme starting in the epoch is built with the style its organisation currently prefers (epsilon-greedy over learned values; style = the
sophistication lever the typology generators already use: low 0.15, medium 0.5, high 0.85); after the epoch the MONITOR runs over the ledger up to the epoch's end and every
scheme with at least one alerted transaction counts as caught; the organisation's value for that style moves toward 0 when caught and toward 1 when not (learning rate LR).
Default monitor: the regtech software layer's `AMLMonitor` (src/nyaya_verify/regtech/aml.py), the rule and graph scenarios from the KB. Any callable
`monitor(txns, monthly_income) -> set of alerted txn_ids` can replace it (for example a live bank agent's decisions).
Two levers are learned: the typology an organisation runs (from its own portfolio, so crime can DISPLACE toward whatever the monitor misses) and the style (sophistication). A negative result found while building this:
style alone barely changes what the regtech monitor catches (80% low, 83% medium, 88% high on a medium world), so typology choice carries the adaptation. Limits, stated: the monitor is fixed (no regulator adaptation here; see validation/adaptive.py for the arms race), the
reward is detection of any scheme transaction, not seizure or loss. Crime flows are not balance-constrained (illicit proceeds enter from outside)."""
from __future__ import annotations

import random
from datetime import datetime, timedelta

from .model import EPOCH

STYLES = {"low": 0.15, "medium": 0.5, "high": 0.85}
EPS, LR, Q0, SHARE = 0.15, 0.4, 0.6, 0.25
LOOKBACK_DAYS = 10_000                      # the monitor sees the full history up to the epoch end, as a bank's does (a 45-day window starved the behaviour-change rules and under-detected: found when docking)
REVIEW_DAYS = 30
FMT = {"ACH": "ach", "DD": "ach", "card_purchase": "card"}


def make_default_monitor():
    from nyaya_verify.regtech.aml import AMLMonitor

    mon = AMLMonitor()

    def run(txns, monthly_income):
        alerts = mon.analyze(txns, monthly_income)
        by_txn: dict[str, set] = {}
        for a in alerts:
            for t in a.txn_ids:
                by_txn.setdefault(t, set()).add(a.scenario)
        return by_txn
    return run


def make_monitor(w):
    """The monitor for this world's config: base (regtech rules or the live pipeline), optionally run per bank."""
    cfg = w.cfg
    if cfg.monitor == "live":
        from nyaya_verify.live.monitor import LiveMonitor
        tier = _train_ml_tier(cfg)
        base = windowed(LiveMonitor(models={"aml": tier}), REVIEW_DAYS)
    elif cfg.monitor == "regtech":
        base = make_default_monitor()
    else:
        raise ValueError(f"unknown monitor {cfg.monitor!r}")
    return per_bank(base, {a["account_id"]: a["bank_id"] for a in w.led.accounts}) if cfg.per_bank else base


def _train_ml_tier(cfg):
    """The bank's ML tier, trained on a DIFFERENT seed of the same world size (as in the live arena), never on the world being generated."""
    from dataclasses import replace

    from nyaya_verify.live.arena import Arena, LiveConfig
    from nyaya_verify.regtech.ml import MLTier, split

    from .release import build

    tseed = cfg.seed + 1000
    w = build(replace(cfg, seed=tseed, adaptive=False, monitor="regtech", per_bank=False))
    a = Arena(w, LiveConfig(seed=tseed, tiers=("rules",), observe_only=True, collect_rows=True, screening=False, fraud=False, adaptive_crime=False)).run()
    rows, y = zip(*a.rows)
    xa, ya, _, _ = split(list(rows), list(y), 0.2, 0)
    return MLTier.train(xa, ya, kind="gbt")


def windowed(base, days: int):
    """A bank's case review looks at one review window at a time (LiveMonitor evaluates its input as one window); apply it to consecutive windows of the history and union the flags."""
    def run(txns, monthly_income):
        if not txns:
            return {}
        t0 = min(t.ts for t in txns)
        chunks: dict[int, list] = {}
        for t in txns:
            chunks.setdefault((t.ts - t0).days // days, []).append(t)
        flagged: dict[str, set] = {}
        for k in sorted(chunks):
            for tid, sc in base(chunks[k], monthly_income).items():
                flagged.setdefault(tid, set()).update(sc)
        return flagged
    return run


def per_bank(base, bank_of: dict):
    """Per-bank visibility: a bank sees a transaction only if one side is its own customer (it still sees the counterparty account id, as in a payment message),
    runs the monitor on that view with its own customers' incomes, and a transaction counts as alerted if ANY bank that sees it alerts on it. Patterns that span banks
    (cycles through several banks, fan-in across many banks) are therefore seen in part, which the pooled view cannot show."""
    def run(txns, monthly_income):
        views: dict = {}
        for t in txns:
            for b in {bank_of.get(t.src), bank_of.get(t.dst)} - {None}:
                views.setdefault(b, []).append(t)
        flagged: dict[str, set] = {}
        for b in sorted(views):
            inc = {a: v for a, v in monthly_income.items() if bank_of.get(a) == b}
            for tid, sc in base(views[b], inc).items():
                flagged.setdefault(tid, set()).update(sc)
        return flagged
    return run


def _window_txns(led, lo_day: float, hi_day: float):
    from nyaya_verify.regtech.aml import Txn

    lo, hi = EPOCH + timedelta(days=lo_day), EPOCH + timedelta(days=hi_day)
    out = []
    for t in led.txns:
        ts = datetime.fromisoformat(t["ts"])
        if lo <= ts <= hi:
            out.append(Txn(t["txn_id"], ts, t["src_account"], t["dst_account"], t["amount"], FMT.get(t["payment_format"], t["payment_format"])))
    return out


def run_epochs(w, sim, items, orgs, span: int, n_epochs: int, monitor=None):
    """items: list of (day, typology, org); a slot's typology is the planned one only for fixed items (sanctions evasion extras, flagged by typology starting with '!').
    Every other slot keeps its organisation and day, but the organisation chooses WHICH typology from its own portfolio and which style, each by epsilon-greedy over learned values."""
    monitor = monitor or make_monitor(w)
    rng = random.Random(f"{w.cfg.seed}:adapt")
    qs = {o.oid: dict.fromkeys(STYLES, Q0) for o in orgs}                      # style values
    qt = {o.oid: {t: Q0 for t in o.typologies} for o in orgs}                    # typology values (displacement between typologies)
    income = {a["account_id"]: a["monthly_income"] for a in w.led.accounts}
    items = sorted(items, key=lambda x: (x[0], x[1], x[2].oid))
    lo0, E = 10, max(10, -(-(span - 10 + 1) // n_epochs))
    log = []

    def pick(vals):
        return rng.choice(list(vals)) if rng.random() < EPS else max(vals, key=lambda k: (vals[k], rng.random()))
    for k in range(n_epochs):
        e0, e1 = lo0 + k * E, lo0 + (k + 1) * E
        batch = [it for it in items if (it[0] >= e0 and (it[0] < e1 or k == n_epochs - 1))]
        built = []
        for d0, typ, org in batch:
            fixed = typ.startswith("!")
            typ = typ.lstrip("!") if fixed else pick(qt[org.oid])
            style = pick(qs[org.oid])
            org.sophistication = STYLES[style]
            built.append((org, style, typ, fixed, getattr(sim, typ)(org, d0)))
        if not built:
            continue
        alerted = monitor(_window_txns(w.led, e0 - LOOKBACK_DAYS, e1 + 10), income)
        for org, style, typ, fixed, sc in built:
            hit = {t: alerted[t] for t in sc["txn_ids"] if t in alerted}
            caught = bool(hit)
            r = 0.0 if caught else 1.0
            for o in orgs:                                   # own experience at full rate, other organisations' experience at SHARE (criminal networks talk)
                rate = LR if o.oid == org.oid else LR * SHARE
                qs[o.oid][style] += rate * (r - qs[o.oid][style])
                if typ in qt[o.oid] and not fixed:
                    qt[o.oid][typ] += rate * (r - qt[o.oid][typ])
            sc["style"] = style
            log.append({"epoch": k, "org": org.oid, "scheme_id": sc["scheme_id"], "typology": typ, "style": style, "fixed_slot": int(fixed), "caught": int(caught),
                        "alerted_txns": len(hit), "scenarios": ";".join(sorted({s for v in hit.values() for s in v}))})
    w.adaptation = {"log": log, "q_style": qs, "q_typology": qt, "epochs": n_epochs, "epoch_days": E}
    return log
