"""AML: agent-based baseline behaviour + typology injection + hard-negative decoys + SAR facts."""
from __future__ import annotations

import random
from dataclasses import dataclass, field

from . import common as C

THRESHOLD = 10_000.0


@dataclass
class Ledger:
    customers: list[dict] = field(default_factory=list)
    accounts: list[dict] = field(default_factory=list)
    txns: list[dict] = field(default_factory=list)
    schemes: list[dict] = field(default_factory=list)
    ix: dict = field(default_factory=dict)      # txn_id -> row, kept incrementally (avoids O(schemes x txns) rebuilds)
    _n: int = 0

    def add(self, day: float, src: str, dst: str, amount: float, fmt: str = "wire", **lab) -> str:
        self._n += 1
        tid = f"T{self._n:08d}"
        row = {"txn_id": tid, "ts": C.ts(day), "src_account": src, "dst_account": dst,
                          "amount": round(amount, 2), "currency": C.CURRENCY, "payment_format": fmt,
                          "label": 0, "scheme_id": "", "typology": "", "decoy_type": "", **lab}
        self.txns.append(row)
        self.ix[tid] = row
        return tid


def _mark(led: Ledger, tids: list[str], sid: str, typ: str = "", decoy: str = "") -> None:
    ix = led.ix
    for t in tids:
        r = ix[t]
        r["scheme_id"] = sid
        if typ:
            r["label"], r["typology"] = 1, typ
        else:
            r["decoy_type"] = decoy


def build_population(rng: random.Random, n_customers: int) -> Ledger:
    led = Ledger()
    n_comp = max(8, n_customers // 8)
    for i in range(n_customers):
        company = i < n_comp
        cid = f"C{i + 1:06d}"
        if company:
            nm = C.company_name(rng)
            first, last = nm, ""
        else:
            first, last = C.person_name(rng)
            nm = f"{first} {last}"
        tier = rng.choices("ABC", [0.86, 0.11, 0.03])[0]
        led.customers.append({"customer_id": cid, "type": "company" if company else "individual", "name": nm,
                              "dob": "" if company else C.dob(rng), "country": C.tier_country(rng, tier),
                              "country_tier": tier, "onboarded_day": -rng.randint(30, 3000),
                              "email": C.fake_email(first.split()[0], last or "corp", i), "phone": C.fake_phone(i)})
        led.accounts.append({"account_id": C.fake_iban(i + 1), "customer_id": cid, "bank_id": f"B{rng.randint(1, 5):02d}",
                             "opened_day": led.customers[-1]["onboarded_day"], "segment": "business" if company else "retail",
                             "monthly_income": C.lognormal(rng, 40000 if company else 3200, 0.6)})
    return led


def baseline(rng: random.Random, led: Ledger, days: int) -> None:
    comps = [a for a in led.accounts if a["segment"] == "business"]
    retail = [a for a in led.accounts if a["segment"] == "retail"]
    for a in retail:
        emp = rng.choice(comps)
        sal = a["monthly_income"]
        for m in range(0, days, 30):
            led.add(C.rand_time(rng, m + rng.randint(0, 2)), emp["account_id"], a["account_id"], sal * rng.uniform(0.98, 1.02), "ACH")
        landlord = rng.choice(retail)
        if landlord is not a:
            for m in range(0, days, 30):
                led.add(C.rand_time(rng, m + rng.randint(3, 6)), a["account_id"], landlord["account_id"], sal * rng.uniform(0.25, 0.35), "ACH")
        for _ in range(rng.randint(4, 14)):
            led.add(C.rand_time(rng, rng.randint(0, days - 1), False), a["account_id"], rng.choice(comps)["account_id"],
                    C.lognormal(rng, 45, 0.9), "card")
        if rng.random() < 0.25:
            led.add(C.rand_time(rng, rng.randint(0, days - 1)), a["account_id"], a["account_id"], C.lognormal(rng, 200, 0.6), "cash_withdrawal")
    for a in comps:
        for _ in range(rng.randint(3, 9)):
            led.add(C.rand_time(rng, rng.randint(0, days - 1)), a["account_id"], rng.choice(comps)["account_id"],
                    C.lognormal(rng, 6000, 0.9), "wire")


def _pick(rng, pool, k, exclude=()):
    ok = [a for a in pool if a["account_id"] not in exclude]
    return rng.sample(ok, min(k, len(ok)))


def _scheme(led, sid, typ, kind, tids, accts, flags, facts) -> dict:
    ix = led.ix
    amt = round(sum(ix[t]["amount"] for t in tids), 2)
    days = sorted(ix[t]["ts"] for t in tids)
    s = {"scheme_id": sid, "kind": kind, "typology": typ, "accounts": accts, "txn_ids": tids, "n_txns": len(tids),
         "total_amount": amt, "start": days[0], "end": days[-1], "red_flags": flags, "expected_sar": kind == "laundering",
         "facts": facts}
    led.schemes.append(s)
    return s


def inject(rng: random.Random, led: Ledger, days: int, counts: dict[str, int], variants: bool = False, extended: bool = False) -> None:
    retail = [a for a in led.accounts if a["segment"] == "retail"]
    comps = [a for a in led.accounts if a["segment"] == "business"]
    used: set[str] = set()
    n = 0

    def sid(p):
        nonlocal n
        n += 1
        return f"S{n:05d}"

    both = retail + comps
    ok_lists: dict[int, tuple[list, set]] = {}     # pool id -> (unused accounts in pool order, member ids); same draws as filtering each time

    fast = len(retail) > 100_000      # large sizes: rejection sampling (different draw stream; exact-filter sampling is quadratic)

    def take(pool, k):
        if fast:
            r = []
            while len(r) < k:
                a = pool[rng.randrange(len(pool))]
                if a["account_id"] not in used and a not in r: r.append(a)
            used.update(a["account_id"] for a in r)
            return r
        if pool is not retail and pool is not comps:
            pool = both if len(pool) == len(both) else pool
        ent = ok_lists.get(id(pool))
        if ent is None:
            ent = ([a for a in pool if a["account_id"] not in used], {a["account_id"] for a in pool})
            ok_lists[id(pool)] = ent
        r = rng.sample(ent[0], min(k, len(ent[0])))
        for a in r:
            used.add(a["account_id"])
            for lst, mem in ok_lists.values():
                if a["account_id"] in mem: lst.remove(a)
        return r

    for _ in range(counts.get("structuring", 0)):
        split = extended and rng.random() < 0.5
        accs, (dest,) = take(retail, 3 if split else 1), take(retail, 1)
        a = accs[0]
        d0 = rng.randint(0, days - 20)
        tids = [led.add(C.rand_time(rng, d0 + i * rng.randint(1, 2)), accs[i % len(accs)]["account_id"], accs[i % len(accs)]["account_id"],
                        rng.uniform(0.9, 0.99) * THRESHOLD, "cash_deposit") for i in range(rng.randint(6, 10) if split else rng.randint(4, 8))]
        ix_ = led.ix
        deposits = list(tids)
        for acc in accs:
            tot = sum(ix_[t]["amount"] for t in deposits if ix_[t]["src_account"] == acc["account_id"])
            if tot: tids.append(led.add(C.rand_time(rng, d0 + 12), acc["account_id"], dest["account_id"], tot * 0.97, "wire"))
        i = sid(0); _mark(led, tids, i, "structuring")
        sc = _scheme(led, i, "structuring", "laundering", tids, [x["account_id"] for x in accs] + [dest["account_id"]],
                     ["cash_deposits_just_below_threshold", "rapid_onward_wire"], {"subject": a["account_id"], "beneficiary": dest["account_id"]})
        if extended: sc.update(variant="split_accounts" if split else "base", evasion="high" if split else "low")
    for _ in range(counts.get("smurfing_fan_in", 0)):
        k = rng.randint(8, 16)
        two = extended and rng.random() < 0.5
        senders, cols, (ben,) = take(retail, k), take(retail, 2 if two else 1), take(comps, 1)
        d0 = rng.randint(0, days - 10)
        tids = [led.add(C.rand_time(rng, d0 + rng.uniform(0, 3)), s["account_id"], cols[j % len(cols)]["account_id"], rng.uniform(2000, 9000), "wire") for j, s in enumerate(senders)]
        ix_ = led.ix
        inflow = list(tids)
        for col in cols:
            tot = sum(ix_[t]["amount"] for t in inflow if ix_[t]["dst_account"] == col["account_id"])
            tids.append(led.add(C.rand_time(rng, d0 + 4), col["account_id"], ben["account_id"], tot * 0.96, "wire"))
        i = sid(0); _mark(led, tids, i, "smurfing_fan_in")
        sc = _scheme(led, i, "smurfing_fan_in", "laundering", tids, [c["account_id"] for c in cols] + [ben["account_id"]] + [s["account_id"] for s in senders],
                     ["many_unrelated_senders", "short_window", "immediate_forwarding"], {"subject": cols[0]["account_id"], "beneficiary": ben["account_id"], "n_senders": len(senders)})
        if extended: sc.update(variant="two_collectors" if two else "base", evasion="high" if two else "low")
    for _ in range(counts.get("fan_out_layering", 0)):
        (src,), mids = take(comps, 1), take(retail, rng.randint(6, 14))
        (end,) = take(comps, 1)
        d0 = rng.randint(0, days - 10)
        big = rng.uniform(60000, 200000)
        tids = [led.add(C.rand_time(rng, d0), end["account_id"], src["account_id"], big, "wire")]
        share = big * 0.97 / len(mids)
        for m in mids:
            tids.append(led.add(C.rand_time(rng, d0 + rng.uniform(0.2, 2)), src["account_id"], m["account_id"], share, "wire"))
        for m in mids:
            tids.append(led.add(C.rand_time(rng, d0 + rng.uniform(2.2, 5)), m["account_id"], end["account_id"], share * 0.98, "wire"))
        i = sid(0); _mark(led, tids, i, "fan_out_layering")
        _scheme(led, i, "fan_out_layering", "laundering", tids, [src["account_id"], end["account_id"]] + [m["account_id"] for m in mids],
                ["large_inflow_split_to_many", "funds_return_to_origin_group"], {"subject": src["account_id"], "beneficiary": end["account_id"], "n_intermediaries": len(mids)})
    for _ in range(counts.get("cycle", 0)):
        ring = take(both, rng.randint(3, 6))
        d0 = rng.randint(0, days - 12)
        amt = rng.uniform(15000, 90000)
        opts = [("base", "low", 0.0), ("split_hops", "medium", 0.5), ("split_hops", "high", 1.0)] + ([("long_dwell", "high", 0.0)] if extended else [])
        var, ev, frac = ("base", "low", 0.0) if not variants else rng.choice(opts)
        gap = (lambda: rng.uniform(25, 35)) if var == "long_dwell" else (lambda: rng.uniform(0.5, 2))
        tids, extra = [], []
        for j in range(len(ring)):
            amt *= 0.985
            a, b, when = ring[j]["account_id"], ring[(j + 1) % len(ring)]["account_id"], d0 + j * gap()
            if frac > 0 and rng.random() < frac:    # hop split in two halves via two fresh intermediaries
                for m in take(retail, 2):
                    extra.append(m["account_id"])
                    tids.append(led.add(C.rand_time(rng, when), a, m["account_id"], amt / 2, "wire"))
                    tids.append(led.add(C.rand_time(rng, when + 0.4), m["account_id"], b, amt / 2 * 0.995, "wire"))
            else:
                tids.append(led.add(C.rand_time(rng, when), a, b, amt, "wire"))
        i = sid(0); _mark(led, tids, i, "cycle")
        sc = _scheme(led, i, "cycle", "laundering", tids, [a["account_id"] for a in ring] + extra, ["circular_flow_back_to_origin", "no_economic_purpose"],
                     {"subject": ring[0]["account_id"], "ring_length": len(ring)})
        if variants: sc.update(variant=var, evasion=ev)
    for _ in range(counts.get("rapid_pass_through", 0)):
        (mule,), (src,), (dst,) = take(retail, 1), take(comps, 1), take(retail, 1)
        var, ev, dwell = ("base", "low", 0.3) if not variants else rng.choice([("base", "low", 0.3), ("long_dwell", "medium", 10.0), ("long_dwell", "high", 30.0)])
        d0 = rng.randint(0, days - 12)
        tids = []
        for r in range(rng.randint(3, 6)):
            x = rng.uniform(5000, 30000)
            tids.append(led.add(C.rand_time(rng, d0 + r * 2), src["account_id"], mule["account_id"], x, "wire"))
            tids.append(led.add(C.rand_time(rng, d0 + r * 2 + dwell), mule["account_id"], dst["account_id"], x * 0.97, "wire"))
        i = sid(0); _mark(led, tids, i, "rapid_pass_through")
        sc = _scheme(led, i, "rapid_pass_through", "laundering", tids, [mule["account_id"], src["account_id"], dst["account_id"]],
                     ["funds_forwarded_within_hours" if dwell < 1 else "funds_forwarded_after_dwell", "pass_through_ratio_over_0.9"], {"subject": mule["account_id"], "beneficiary": dst["account_id"]})
        if variants: sc.update(variant=var, evasion=ev)
    for _ in range(counts.get("trade_over_invoicing", 0)):
        (buyer,), (seller,) = take(comps, 1), take(comps, 1)
        d0 = rng.randint(0, days - 10)
        bench = rng.uniform(8000, 20000)
        mult = rng.uniform(3, 5)
        tids = [led.add(C.rand_time(rng, d0 + j * 2), buyer["account_id"], seller["account_id"], bench * mult, "wire") for j in range(rng.randint(2, 4))]
        i = sid(0); _mark(led, tids, i, "trade_over_invoicing")
        _scheme(led, i, "trade_over_invoicing", "laundering", tids, [buyer["account_id"], seller["account_id"]],
                ["invoice_value_far_above_benchmark"], {"subject": buyer["account_id"], "beneficiary": seller["account_id"], "benchmark_unit_value": round(bench, 2)})
    # hard negatives: look like typologies but have a documented economic purpose
    for _ in range(counts.get("decoy_payroll_fan_out", 0)):
        (emp,), staff = take(comps, 1), take(retail, rng.randint(8, 14))
        d0 = rng.randint(0, days - 3)
        bonus = rng.random() < 0.5
        tids = [led.add(C.rand_time(rng, d0), emp["account_id"], s["account_id"], rng.uniform(5000, 9000) if bonus else s["monthly_income"], "ACH") for s in staff]
        i = sid(0); _mark(led, tids, i, decoy="payroll_fan_out")
        _scheme(led, i, "payroll_fan_out", "benign_lookalike", tids, [emp["account_id"]] + [s["account_id"] for s in staff], [], {"subject": emp["account_id"]})
    for _ in range(counts.get("decoy_rent_fan_in", 0)):
        (ll,), ten = take(retail, 1), take(retail, rng.randint(8, 14))
        d0 = rng.randint(0, days - 3)
        big = rng.random() < 0.5   # commercial landlord: rents large enough to look like fan-in
        tids = [led.add(C.rand_time(rng, d0 + rng.uniform(0, 2)), t["account_id"], ll["account_id"], rng.uniform(2000, 4500) if big else rng.uniform(700, 1400), "ACH") for t in ten]
        i = sid(0); _mark(led, tids, i, decoy="rent_fan_in")
        _scheme(led, i, "rent_fan_in", "benign_lookalike", tids, [ll["account_id"]] + [t["account_id"] for t in ten], [], {"subject": ll["account_id"]})
    for _ in range(counts.get("decoy_cash_business", 0)):
        (b,) = take(comps, 1)
        d0 = rng.randint(0, days - 20)
        tids = [led.add(C.rand_time(rng, d0 + j), b["account_id"], b["account_id"], rng.uniform(1500, 9500), "cash_deposit") for j in range(rng.randint(5, 12))]
        i = sid(0); _mark(led, tids, i, decoy="cash_intensive_business")
        _scheme(led, i, "cash_intensive_business", "benign_lookalike", tids, [b["account_id"]], [], {"subject": b["account_id"]})
    for _ in range(counts.get("decoy_reimbursement_round_trip", 0)):
        a, b = take(both, 2)
        d0 = rng.randint(0, days - 6)
        x = rng.uniform(500, 3000)
        tids = [led.add(C.rand_time(rng, d0), a["account_id"], b["account_id"], x, "ACH"), led.add(C.rand_time(rng, d0 + 3), b["account_id"], a["account_id"], x, "ACH")]
        i = sid(0); _mark(led, tids, i, decoy="reimbursement_round_trip")
        _scheme(led, i, "reimbursement_round_trip", "benign_lookalike", tids, [a["account_id"], b["account_id"]], [], {"subject": a["account_id"]})


SIZES = {  # customers, per-typology scheme counts
    "tiny": (300, 4), "small": (2000, 25), "medium": (20000, 250), "large": (200000, 2500)}


def build(rng: random.Random, size: str, days: int = 90, variants: bool = False, extended: bool = False) -> Ledger:
    ncust, k = SIZES[size]
    led = build_population(rng, ncust)
    baseline(rng, led, days)
    counts = {t: k for t in ["structuring", "smurfing_fan_in", "fan_out_layering", "cycle", "rapid_pass_through", "trade_over_invoicing"]}
    counts.update({d: max(2, k) for d in ["decoy_payroll_fan_out", "decoy_rent_fan_in", "decoy_cash_business", "decoy_reimbursement_round_trip"]})
    inject(rng, led, days, counts, variants or extended, extended)
    led.txns.sort(key=lambda t: t["ts"])
    return led
