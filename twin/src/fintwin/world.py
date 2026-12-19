"""World builder + baseline (lawful) economic behaviour of every agent over the simulated period."""
from __future__ import annotations

import itertools
import random
from dataclasses import dataclass, field
from datetime import timedelta

from . import names
from .geo import build_jurisdictions, gini_to_sigma
from .model import EPOCH, Business, Ledger, Person, fake_iban, lognormal
from .sources import load_snapshots
from .timing import event_days

SECTORS = {  # sector: (weight, cash_share, revenue multiple of local median income)
    "retail": (0.22, 0.45, 9), "restaurant": (0.14, 0.55, 7), "construction": (0.10, 0.10, 14),
    "consulting": (0.14, 0.01, 10), "import_export": (0.12, 0.00, 30), "transport": (0.08, 0.15, 10),
    "car_wash": (0.03, 0.80, 5), "nightlife": (0.03, 0.75, 8), "real_estate": (0.06, 0.02, 20),
    "tech": (0.08, 0.00, 16)}


@dataclass
class Config:
    seed: int = 7
    n_persons: int = 4000
    days: int = 180
    laundering_per_1000: float = 14.0     # laundering schemes per 1000 persons
    decoys_per_laundering: float = 1.0
    n_watch: int = 400
    fraud_scenarios: int = 120
    card_share: float = 0.5               # share of persons with a card in the card-network view
    sanction_evasion: int = 6
    persist_world: bool = True
    adaptive: bool = False                # opt-in: organisations learn their evasion style from a monitor's alerts (adaptation.py)
    adaptive_epochs: int = 4
    monitor: str = "regtech"               # adaptive only: "regtech" (rules) or "live" (the live bank pipeline's LiveMonitor: agent decisions accepted by Nyaya)
    per_bank: bool = False                # adaptive only: each bank runs the monitor on its own customers' transactions, so cross-bank patterns are seen only in part
    variants: bool = False                # opt-in graph-visible evasion variants (split-hop cycles, long-dwell pass-through)
    attack: dict | None = None            # opt-in attacker strategy for co-evolution: {"weights": {typology: w}, "soph": 0..1, "jitter": 0..1} (typologies drawn by weight; every org gets this sophistication)


@dataclass
class World:
    cfg: Config
    js: dict
    banks: list
    persons: list
    businesses: list
    orgs: list = field(default_factory=list)
    led: Ledger = field(default_factory=Ledger)
    ownership: list = field(default_factory=list)
    screening: dict = field(default_factory=dict)
    fraud: dict = field(default_factory=dict)
    provenance: dict = field(default_factory=dict)
    acct_country: dict = field(default_factory=dict)
    acct_owner: dict = field(default_factory=dict)
    watch: list = field(default_factory=list)


def _wchoice(rng, items, weights):
    return rng.choices(items, weights)[0]


def build_world(cfg: Config) -> World:
    rng = random.Random(f"{cfg.seed}:world")
    wb, ofac = load_snapshots()
    js = build_jurisdictions(wb, ofac)
    keys = sorted(js)
    w_pop = [js[k].pop ** 0.5 for k in keys]
    # banks
    banks = []
    for k in keys:
        n = max(1, round((js[k].pop / 1e6) ** 0.25)) if js[k].pop > 2e5 else 1
        for i in range(min(n, 4)):
            b = {"bank_id": f"B{len(banks) + 1:03d}", "country": k, "size": rng.uniform(0.5, 2.0),
                 "screening_quality": round(min(0.99, max(0.5, 0.75 + 0.2 * (1 - js[k].exposure) + rng.gauss(0, 0.05))), 3)}
            banks.append(b)
            js[k].banks.append(b)
    world = World(cfg, js, banks, [], [])
    led = world.led

    def new_account(cid: str, country: str, kind: str, income: float, opened: int) -> tuple[str, str]:
        n = len(led.accounts) + 1
        bks = js[country].banks
        b = rng.choices(bks, [x["size"] for x in bks])[0]
        aid = fake_iban(n)
        led.accounts.append({"account_id": aid, "customer_id": cid, "bank_id": b["bank_id"], "opened_day": opened,
                             "segment": kind, "monthly_income": round(income, 2), "country": country})
        world.acct_country[aid] = country
        world.acct_owner[aid] = cid
        return aid, b["bank_id"]

    def add_customer(cid, typ, name, dob, country, onboarded, i):
        led.customers.append({"customer_id": cid, "type": typ, "name": name, "dob": dob, "country": country,
                              "country_tier": js[country].tier, "onboarded_day": onboarded,
                              "email": f"{''.join(c for c in name.lower() if c.isalpha())[:12]}{i}@example.invalid",
                              "phone": f"+1-555-01{i % 100:02d}"})

    # persons
    persons: list[Person] = []
    for i in range(cfg.n_persons):
        c = _wchoice(rng, keys, w_pop)
        j = js[c]
        sigma = gini_to_sigma(j.gini)
        inc = lognormal(rng, j.median_monthly_income, sigma)
        first, last = names.person_name(rng, j.region)
        age = min(85, max(18, int(rng.gauss(41, 13))))
        dob = (EPOCH - timedelta(days=age * 365 + rng.randint(0, 364))).strftime("%Y-%m-%d")
        p = Person(f"P{i + 1:06d}", c, first, last, dob, inc)
        persons.append(p)
    world.persons = persons
    by_c: dict[str, list] = {}
    for p in persons:
        by_c.setdefault(p.country, []).append(p)
    # businesses
    biz: list[Business] = []
    sec_names = list(SECTORS)
    sec_w = [SECTORS[s][0] for s in sec_names]
    for i in range(max(8, cfg.n_persons // 9)):
        c = _wchoice(rng, sorted(by_c), [len(by_c[k]) for k in sorted(by_c)])
        s = _wchoice(rng, sec_names, sec_w)
        _, cs, mult = SECTORS[s]
        j = js[c]
        rev = min(lognormal(rng, j.median_monthly_income * mult, 0.8) * rng.paretovariate(2.4), j.median_monthly_income * mult * 40)
        biz.append(Business(f"BZ{i + 1:05d}", c, names.company_name(rng, j.region), s, rev, cs))
    world.businesses = biz
    biz_by_c: dict[str, list] = {}
    for b in biz:
        biz_by_c.setdefault(b.country, []).append(b)
    # customers + accounts
    n = 0
    for p in persons:
        n += 1
        onboarded = -rng.randint(30, 3000)
        cid = f"C{n:06d}"
        add_customer(cid, "individual", f"{p.first} {p.last}", p.dob, p.country, onboarded, n)
        p.account, p.bank = new_account(cid, p.country, "retail", p.income, onboarded)
    for b in biz:
        n += 1
        onboarded = -rng.randint(60, 3000)
        cid = f"C{n:06d}"
        add_customer(cid, "company", b.name, "", b.country, onboarded, n)
        b.account, b.bank = new_account(cid, b.country, "business", b.revenue, onboarded)
        owners = by_c.get(b.country)
        if owners:
            b.owner_pid = rng.choice(owners).pid
    # employment, contacts, landlords
    pid_idx = {p.pid: p for p in persons}
    for p in persons:
        if rng.random() < 0.55 and biz_by_c.get(p.country):
            bz = biz_by_c[p.country]
            p.employer = rng.choices(bz, [b.revenue for b in bz])[0].bid
        same = by_c[p.country]
        k = min(len(same) - 1, rng.randint(2, 6))
        p.contacts = [q.pid for q in rng.sample(same, k + 1) if q.pid != p.pid][:k] if k > 0 else []
        if rng.random() < 0.08 and len(persons) > 20:
            p.contacts.append(rng.choice(persons).pid)         # occasional cross-border contact
        p.card = f"K{p.pid[1:]}" if rng.random() < cfg.card_share else None
        p.device = f"D{p.pid[1:]}"
    world.provenance = {"worldbank": {"fetched": wb["fetched"], "countries": len(wb["countries"])},
                        "ofac": {"fetched": ofac["fetched"], "entries": ofac["total_entries"]},
                        "model": "fintwin 0.1.0", "seed": cfg.seed}
    world._pid = pid_idx
    world._bid = {b.bid: b for b in biz}
    world._by_c = by_c
    world._biz_by_c = biz_by_c
    world._merchant_cum = {c: list(itertools.accumulate(b.revenue for b in bz)) for c, bz in biz_by_c.items()}
    world.mandates = []
    return world


DD_SHARE = 0.45          # share of recurring bill relationships paid by direct debit (illustrative; SEPA DD ~ 1/3 of EU non-card volume per ECB)
CARD_PER_MONTH = 4.0     # card purchases per cardholder-month (illustrative)


def run_baseline(world: World) -> None:
    """Lawful economy: payroll, rent, P2P, cash, supplier trade, remittances, cash-business deposits."""
    cfg, js = world.cfg, world.js
    intents: list = []

    class _Intent:                                     # agents propose payments; settlement executes them against balances
        @staticmethod
        def add(day, src, dst, amount, fmt="wire"):
            intents.append((day, src, dst, amount, fmt))
    led = _Intent
    rng = random.Random(f"{cfg.seed}:baseline")
    days = cfg.days
    persons, biz, pid, bid = world.persons, world.businesses, world._pid, world._bid

    def when(day: int, business=True):
        return day + (rng.uniform(8, 18) if business else rng.uniform(0, 24)) / 24.0

    # payroll (month-end, bimodal around 25th-28th) and rent (1st-5th)
    tenants_of: dict[str, list] = {}
    landlords = {c: [p for p in ps if rng.random() < 0.10] for c, ps in world._by_c.items()}
    for p in persons:
        if landlords[p.country] and rng.random() < 0.30:
            ll = rng.choice(landlords[p.country])
            if ll.pid != p.pid:
                tenants_of.setdefault(ll.pid, []).append(p.pid)
                ll.role = "landlord" if ll.role == "civilian" else ll.role
    for m in range(0, days, 30):
        for p in persons:
            if p.employer:
                e = bid[p.employer]
                d = m + 24 + rng.randint(0, 3)
                if d < days:
                    led.add(when(d), e.account, p.account, p.income * rng.uniform(0.98, 1.02), "ACH")
        for ll, ts_ in tenants_of.items():
            lp = pid[ll]
            for t in ts_:
                tp = pid[t]
                d = m + rng.randint(0, 4)
                if d < days:
                    led.add(when(d), tp.account, lp.account, tp.income * rng.uniform(0.25, 0.33), "ACH")
    # monthly bills (utilities, telecom, merchants): preferential attachment to large local businesses
    for p in persons:
        bz = world._biz_by_c.get(p.country)
        if not bz:
            continue
        payees = rng.choices(bz, [b.revenue for b in bz], k=rng.randint(1, 3))
        for b in payees:
            dd = rng.random() < DD_SHARE                     # recurring bills run under a direct-debit mandate (debtor-authorised, creditor-initiated)
            if dd:
                world.mandates.append({"mandate_id": f"MD{len(world.mandates) + 1:07d}", "debtor_account": p.account, "creditor_account": b.account,
                                       "country": p.country, "signed_day": -rng.randint(30, 900)})
            for m in range(0, days, 30):
                d = m + rng.randint(0, 27)
                if d < days:
                    led.add(when(d), p.account, b.account, lognormal(rng, p.income * 0.05, 0.5), "DD" if dd else "ACH")
        if p.card:                                           # card purchases at local merchants (acquirer settlement is not modelled; flows are cardholder -> merchant)
            cum = world._merchant_cum[p.country]
            for t in event_days(rng, CARD_PER_MONTH, days):
                b = rng.choices(bz, cum_weights=cum)[0]
                led.add(t, p.account, b.account, lognormal(rng, max(8.0, p.income * 0.012), 0.7), "card_purchase")
    # peer-to-peer and cash
    for p in persons:
        j = js[p.country]
        if p.contacts:
            for t in event_days(rng, 1.4, days):
                q = pid[rng.choice(p.contacts)]
                fmt = "wire" if q.country != p.country else "ACH"
                led.add(t, p.account, q.account, lognormal(rng, p.income * 0.08, 0.8), fmt)
        for t in event_days(rng, 1.2 + 2.5 * (1 - j.findex / 100), days):
            led.add(t, p.account, p.account, lognormal(rng, p.income * 0.09, 0.6), "cash_withdrawal")
        if rng.random() < 0.15 * (1 - j.findex / 100) * 3:                      # informal-economy cash income
            for t in event_days(rng, 1.5, days):
                led.add(t, p.account, p.account, lognormal(rng, p.income * 0.25, 0.5), "cash_deposit")
    # remittances: migrants in richer countries support family in higher remittance-dependence countries
    recv = [(c, js[c].remit_gdp * js[c].pop ** 0.5) for c in sorted(world._by_c) if js[c].income_group != "High income"]
    rc, rw = [x[0] for x in recv], [x[1] for x in recv]
    for p in persons:
        j = js[p.country]
        if j.income_group == "High income" and rng.random() < 0.05 and rc:
            dc = _wchoice(rng, rc, rw)
            fam = rng.choice(world._by_c[dc])
            p.role = "migrant"
            for m in range(0, days, 30):
                d = m + rng.randint(0, 27)
                if d < days:
                    led.add(when(d), p.account, fam.account, p.income * rng.uniform(0.07, 0.12), "wire")
    # business: cash-intensive deposits (weekly), supplier payments, trade
    for b in biz:
        j = js[b.country]
        if b.cash_share > 0.05:
            for wk in range(0, days, 7):
                amt = b.revenue * b.cash_share / 4.3 * rng.uniform(0.6, 1.4)
                dd = wk + rng.randint(0, 6)
                if dd < days:                                # found by Mesa docking: deposits used to spill past the horizon
                    led.add(when(dd), b.account, b.account, amt, "cash_deposit")
        peers = world._biz_by_c.get(b.country, [])
        for t in event_days(rng, 2.0, days):
            q = rng.choice(peers)
            if q.bid != b.bid:
                x = lognormal(rng, b.revenue * 0.12, 0.7)
                led.add(t, b.account, q.account, x, "wire" if x > 5000 and rng.random() < 0.6 else "ACH")
        if b.sector == "import_export":
            for t in event_days(rng, 0.6, days):
                pc = _wchoice(rng, sorted(world._biz_by_c), [js[c].trade_gdp * js[c].pop ** 0.3 for c in sorted(world._biz_by_c)])
                q = rng.choice(world._biz_by_c[pc])
                led.add(t, b.account, q.account, lognormal(rng, b.revenue * 0.12, 0.7), "wire")
    settle_baseline(world, intents)


def settle_baseline(world, intents) -> None:
    """Execute the proposed lawful payments against balances (settlement.py) and write the executed ones to the ledger in time order."""
    from .settlement import opening_balance, settle
    opening = {a["account_id"]: opening_balance(a["monthly_income"]) for a in world.led.accounts}
    constrained = {p.account for p in world.persons}
    executed, declines, stats, _ = settle(intents, opening, constrained, horizon=world.cfg.days)
    for d, s_, t_, a_, f_ in executed:
        world.led.add(d, s_, t_, a_, f_)
    world.opening_balance = opening
    world.declines = [{"attempt_id": f"A{i + 1:07d}", **x} for i, x in enumerate(declines)]
    world.settlement_stats = stats


def _poisson(rng, lam: float) -> int:
    import math
    if lam <= 0:
        return 0
    if lam > 30:
        return max(0, int(rng.gauss(lam, math.sqrt(lam))))
    L, k, p = math.exp(-lam), 0, 1.0
    while p > L:
        k += 1
        p *= rng.random()
    return k - 1
