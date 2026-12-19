"""Independent Mesa re-implementation of the twin's lawful-economy layer, written from docs/ODD.md.

Population (persons, businesses, accounts, jurisdictions) comes from fintwin.build_world so docking compares
*behaviour*, not demographics. Behaviour is re-implemented as Mesa agents stepped once per simulated day by
Mesa's scheduler (`model.agents.shuffle_do("step")`), with rates exposed as parameters (for sensitivity analysis).
"""
from __future__ import annotations

import math
import random

import mesa

import numpy as np

DEFAULT_PARAMS = dict(
    employment_share=None,       # None: use the employer assigned by build_world
    tenant_share=0.30, landlord_share=0.10,
    rent_lo=0.25, rent_hi=0.33,
    bills_min=1, bills_max=3, bill_frac=0.05, bill_sigma=0.5,
    p2p_per_month=1.4, p2p_frac=0.08, p2p_sigma=0.8,
    cash_base=1.2, cash_exclusion=2.5, cash_frac=0.09, cash_sigma=0.6,
    informal_base=0.15, informal_per_month=1.5, informal_frac=0.25,
    migrant_share=0.05, remit_lo=0.07, remit_hi=0.12,
    biz_cash_threshold=0.05, biz_supplier_per_month=2.0, biz_supplier_frac=0.12, biz_sigma=0.7,
    biz_trade_per_month=0.6,
    dd_share=0.45, card_per_month=4.0, card_ticket_frac=0.012, card_sigma=0.7,
)


def poisson(rng: random.Random, lam: float) -> int:
    """Exact Poisson draw (Knuth for small lam, PTRS-free normal approx only when lam > 500)."""
    if lam <= 0:
        return 0
    if lam > 500:
        return max(0, round(rng.gauss(lam, math.sqrt(lam))))
    L, k, p = math.exp(-lam), 0, 1.0
    while p > L:
        k += 1
        p *= rng.random()
    return k - 1


WEEKDAY_W = np.array([1.0, 1.0, 1.0, 1.0, 1.0, 0.45, 0.30])     # Mon..Sun; ODD section 3 (values, not code, are shared with fintwin)


def lognormal(rng, median, sigma):
    """Own sampler (numpy Generator), not fintwin.model.lognormal."""
    return float(rng.lognormal(math.log(max(median, 1e-6)), sigma))


def event_days(rng, per_month, days, cluster_mean=2.5, scale=0.8, epoch_dow=3):
    """Own implementation of the ODD's bursty, weekday-weighted event process with numpy (vectorised); independent code from fintwin.timing."""
    if per_month <= 0:
        return []
    lam = per_month * days / 30 / WEEKDAY_W.mean()
    n_c = rng.poisson(lam / cluster_mean)
    if n_c == 0:
        return []
    centres = rng.uniform(0, days, n_c)
    sizes = 1 + rng.poisson(cluster_mean - 1, n_c)
    t = np.repeat(centres, sizes)
    off = rng.exponential(scale, t.size) * rng.choice([-1.0, 1.0], t.size) * (np.repeat(sizes, sizes) > 1)
    t = t + off
    t = t[(t >= 0) & (t < days)]
    keep = rng.random(t.size) < WEEKDAY_W[(t.astype(int) + epoch_dow) % 7]
    return sorted(t[keep].tolist())


class PersonAgent(mesa.Agent):
    def __init__(self, model, p):
        super().__init__(model)
        self.p = p
        self.payday = self.rentday = self.remitday = 0
        self.tenant_of = None
        self.sched: dict = {}                    # day -> {kind: [event times]}, drawn at init (bursty, weekday-weighted)
        self.payees: list = []
        self.dd: list = []
        self.billdays: list = []
        self.informal = False
        self.migrant_to = None

    def step(self):
        m, d = self.model, self.model.day
        dom = d % 30
        P, rng, p = m.P, m.random, self.p
        if dom == 0:                                    # monthly schedule draws
            self.payday = 24 + rng.randint(0, 3)
            self.rentday = rng.randint(0, 4)
            self.remitday = rng.randint(0, 27)
            self.billdays = [rng.randint(0, 27) for _ in self.payees]
        if p.employer and dom == self.payday:
            e = m.bid[p.employer]
            m.pay(e.account, p.account, p.income * rng.uniform(0.98, 1.02), "ACH", business=True)
        if self.tenant_of and dom == self.rentday:
            m.pay(p.account, self.tenant_of.account, p.income * rng.uniform(P["rent_lo"], P["rent_hi"]), "ACH", business=True)
        for b, bd, dd in zip(self.payees, self.billdays, self.dd):
            if dom == bd:
                m.pay(p.account, b.account, lognormal(m.rng, p.income * P["bill_frac"], P["bill_sigma"]), "DD" if dd else "ACH", business=True)
        for t in self.sched.get(d, {}).get("p2p", ()):
            q = m.pid[rng.choice(p.contacts)]
            m.pay(p.account, q.account, lognormal(m.rng, p.income * P["p2p_frac"], P["p2p_sigma"]),
                  "wire" if q.country != p.country else "ACH", at=t)
        for t in self.sched.get(d, {}).get("card", ()):
            b = m.world._biz_by_c[p.country][int(np.searchsorted(m.cum[p.country], m.rng.random() * m.cum[p.country][-1], side="right"))]
            m.pay(p.account, b.account, lognormal(m.rng, max(8.0, p.income * P["card_ticket_frac"]), P["card_sigma"]), "card_purchase", at=t)
        for t in self.sched.get(d, {}).get("cash", ()):
            m.pay(p.account, p.account, lognormal(m.rng, p.income * P["cash_frac"], P["cash_sigma"]), "cash_withdrawal", at=t)
        for t in self.sched.get(d, {}).get("informal", ()):
            m.pay(p.account, p.account, lognormal(m.rng, p.income * P["informal_frac"], 0.5), "cash_deposit", at=t)
        if self.migrant_to and dom == self.remitday:
            m.pay(p.account, self.migrant_to.account, p.income * rng.uniform(P["remit_lo"], P["remit_hi"]), "wire", business=True)


class BusinessAgent(mesa.Agent):
    def __init__(self, model, b):
        super().__init__(model)
        self.b = b
        self.depday = 0
        self.sched: dict = {}

    def step(self):
        m, d, P, rng, b = self.model, self.model.day, self.model.P, self.model.random, self.b
        if b.cash_share > P["biz_cash_threshold"]:
            if d % 7 == 0:
                self.depday = rng.randint(0, 6)
            if d % 7 == self.depday:
                m.pay(b.account, b.account, b.revenue * b.cash_share / 4.3 * rng.uniform(0.6, 1.4), "cash_deposit", business=True)
        peers = m.world._biz_by_c.get(b.country, [])
        for t in self.sched.get(d, {}).get("supplier", ()):
            q = rng.choice(peers)
            if q.bid != b.bid:
                x = lognormal(m.rng, b.revenue * P["biz_supplier_frac"], P["biz_sigma"])
                m.pay(b.account, q.account, x, "wire" if x > 5000 and rng.random() < 0.6 else "ACH", at=t)
        for t in self.sched.get(d, {}).get("trade", ()):
            pc = m.trade_countries[rng.choices(range(len(m.trade_w)), m.trade_w)[0]]
            q = rng.choice(m.world._biz_by_c[pc])
            m.pay(b.account, q.account, lognormal(m.rng, b.revenue * P["biz_supplier_frac"], P["biz_sigma"]), "wire", at=t)


class TwinModel(mesa.Model):
    def __init__(self, world, seed: int, params: dict | None = None):
        super().__init__(rng=seed)
        self.world, self.js, self.P = world, world.js, {**DEFAULT_PARAMS, **(params or {})}
        self.pid, self.bid = world._pid, world._bid
        self.day = 0
        self.txns: list = []
        self._today = 0
        P, rng = self.P, self.random
        self.cum = {c: np.cumsum([b.revenue for b in bz]) for c, bz in world._biz_by_c.items()}
        self.trade_countries = sorted(world._biz_by_c)
        self.trade_w = [self.js[c].trade_gdp * self.js[c].pop ** 0.3 for c in self.trade_countries]
        # agents
        self.people = [PersonAgent(self, p) for p in world.persons]
        self.firms = [BusinessAgent(self, b) for b in world.businesses]
        landlords = {c: [p for p in ps if rng.random() < P["landlord_share"]] for c, ps in world._by_c.items()}
        for a in self.people:
            p = a.p
            if landlords[p.country] and rng.random() < P["tenant_share"]:
                ll = rng.choice(landlords[p.country])
                if ll.pid != p.pid:
                    a.tenant_of = ll
            bz = world._biz_by_c.get(p.country)
            if bz:
                a.payees = rng.choices(bz, [b.revenue for b in bz], k=rng.randint(P["bills_min"], P["bills_max"]))
                a.dd = [rng.random() < P["dd_share"] for _ in a.payees]
            fi = self.js[p.country].findex / 100
            a.informal = rng.random() < P["informal_base"] * (1 - fi) * 3
        rc = [(c, self.js[c].remit_gdp * self.js[c].pop ** 0.5) for c in sorted(world._by_c) if self.js[c].income_group != "High income"]
        for a in self.people:
            p = a.p
            if self.js[p.country].income_group == "High income" and rng.random() < P["migrant_share"] and rc:
                dc = rng.choices([x[0] for x in rc], [x[1] for x in rc])[0]
                a.migrant_to = rng.choice(world._by_c[dc])
        horizon = self.horizon = int(world.cfg.days)
        for a in self.people:
            p = a.p
            fi = self.js[p.country].findex / 100
            kinds = [("p2p", P["p2p_per_month"] if p.contacts else 0), ("cash", P["cash_base"] + P["cash_exclusion"] * (1 - fi)),
                     ("informal", P["informal_per_month"] if a.informal else 0),
                     ("card", P["card_per_month"] if (p.card and world._biz_by_c.get(p.country)) else 0)]
            for k, rate in kinds:
                for t in event_days(self.rng, rate, horizon):
                    a.sched.setdefault(int(t), {}).setdefault(k, []).append(t)
        for a in self.firms:
            for k, rate in (("supplier", P["biz_supplier_per_month"]), ("trade", P["biz_trade_per_month"] if a.b.sector == "import_export" else 0)):
                for t in event_days(self.rng, rate, horizon):
                    a.sched.setdefault(int(t), {}).setdefault(k, []).append(t)
        self.datacollector = mesa.DataCollector(model_reporters={"txns_today": lambda m: m._today})

    def pay(self, src, dst, amount, fmt, business=False, at=None):
        when = at if at is not None else self.day + (self.random.uniform(8, 18) if business else self.random.uniform(0, 24)) / 24.0
        self.txns.append((when, src, dst, round(amount, 2), fmt))
        self._today += 1

    def step(self):
        self._today = 0
        self.agents.shuffle_do("step")
        self.datacollector.collect(self)
        self.day += 1
        self.steps_done = self.day

    def settled(self):
        """Apply the shared balance constraint (fintwin.settlement) to the proposed payments: returns executed rows and the settlement stats."""
        from fintwin.settlement import opening_balance, settle
        opening = {a["account_id"]: opening_balance(a["monthly_income"]) for a in self.world.led.accounts}
        ex, dec, st, _ = settle(self.txns, opening, {p.account for p in self.world.persons}, horizon=self.world.cfg.days)
        return ex, st

    def run(self, days: int):
        for _ in range(days):
            self.step()
        return self.txns
