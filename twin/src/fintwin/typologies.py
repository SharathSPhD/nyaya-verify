"""Criminal organisations and laundering/evasion typologies, plus benign look-alike (decoy) behaviours.
Typologies are generic, paraphrased patterns (FATF-style red flags), parameterised by org sophistication and
by the jurisdiction structure of the twin (hubs, exposure). Ground truth is recorded as a scheme per episode."""
from __future__ import annotations

import random

from . import names
from .model import THRESHOLD, Business, Org, lognormal
from .world import World, _wchoice

FINSYNTH_TYPOLOGIES = ["structuring", "smurfing_fan_in", "fan_out_layering", "cycle", "rapid_pass_through",
                       "trade_over_invoicing"]
TWIN_TYPOLOGIES = ["shell_layering", "mule_app_scam", "sanctions_evasion", "cash_commingling",
                   "trade_under_invoicing", "phantom_shipment", "multiple_invoicing"]
ALL_TYPOLOGIES = FINSYNTH_TYPOLOGIES + TWIN_TYPOLOGIES
DECOYS = ["payroll_fan_out", "rent_fan_in", "cash_intensive_business", "reimbursement_round_trip",
          "charity_fan_in", "seasonal_cash_peak", "genuine_trade_payment"]


def evasion_level(org) -> str:
    """Bucketed org sophistication: how hard the scheme tries to stay under simple rules."""
    if org is None:
        return "none"
    return "low" if org.sophistication < 0.34 else "medium" if org.sophistication < 0.67 else "high"


class Sim:
    def __init__(self, world: World):
        self.w, self.rng, self.led = world, random.Random(f"{world.cfg.seed}:crime"), world.led
        self.n = 0
        self.used: set[str] = set()
        self.cust_n = len(self.led.customers)
        js = world.js
        self.hubs = [k for k, j in js.items() if j.hub and k in world.js and j.banks]
        self.high = [k for k, j in js.items() if j.tier in ("B", "C") and j.banks]
        self.bank_c = [k for k in js if js[k].banks]

    # ---------------------------------------------------------------- helpers
    def sid(self) -> str:
        self.n += 1
        return f"S{self.n:05d}"

    def when(self, day: float, business=True) -> float:
        return day + (self.rng.uniform(8, 18) if business else self.rng.uniform(0, 24)) / 24.0

    def pick_person(self, role: str | None = None, country: str | None = None):
        pool = self.w._by_c.get(country) if country else self.w.persons
        for _ in range(60):
            p = self.rng.choice(pool or self.w.persons)
            if p.account not in self.used and (role is None or p.role == "civilian"):
                self.used.add(p.account)
                return p
        return self.rng.choice(self.w.persons)

    def pick_biz(self, sector: str | None = None, country: str | None = None, shell: bool | None = None):
        pool = [b for b in self.w.businesses if (sector is None or b.sector == sector)
                and (country is None or b.country == country) and (shell is None or b.shell == shell)]
        pool = [b for b in pool if b.account not in self.used] or pool
        b = self.rng.choice(pool)
        self.used.add(b.account)
        return b

    def new_shell(self, country: str, org: Org, owner_pid: str | None = None, opened: int | None = None) -> Business:
        w, rng = self.w, self.rng
        self.cust_n += 1
        cid = f"C{self.cust_n:06d}"
        nm = names.company_name(rng, w.js[country].region)
        onboarded = opened if opened is not None else -rng.randint(20, 400)
        self.led.customers.append({"customer_id": cid, "type": "company", "name": nm, "dob": "", "country": country,
                                   "country_tier": w.js[country].tier, "onboarded_day": onboarded,
                                   "email": f"shell{self.cust_n}@example.invalid", "phone": f"+1-555-01{self.cust_n % 100:02d}"})
        bks = w.js[country].banks
        b = rng.choices(bks, [x["size"] for x in bks])[0]
        aid = f"XX00SYNT{len(self.led.accounts) + 1:012d}"
        self.led.accounts.append({"account_id": aid, "customer_id": cid, "bank_id": b["bank_id"], "opened_day": onboarded,
                                  "segment": "shell", "monthly_income": round(lognormal(rng, 15000, 0.5), 2), "country": country})
        w.acct_country[aid] = country
        w.acct_owner[aid] = cid
        biz = Business(f"BZ{len(w.businesses) + 1:05d}", country, nm, "consulting", 15000, 0.0, aid, b["bank_id"], True,
                       owner_pid, org.oid)
        w.businesses.append(biz)
        w._bid[biz.bid] = biz
        w._biz_by_c.setdefault(country, []).append(biz)
        if owner_pid:
            w.ownership.append({"owner": w.led.accounts and w.acct_owner[w._pid[owner_pid].account], "owned": cid,
                                "share": round(rng.choice([1.0, 0.51, 0.25]), 2), "kind": rng.choice(["ubo", "nominee", "director"]),
                                "org": org.oid})
        return biz

    def hub_country(self, org: Org) -> str:
        pool = self.hubs if self.rng.random() < 0.4 + 0.5 * org.sophistication else self.high
        return self.rng.choice(pool or self.bank_c)

    def scheme(self, typ: str, kind: str, tids: list, accounts: list, flags: list, facts: dict, org: str = "") -> dict:
        ix = {t: None for t in tids}
        rows = [r for r in self.led.txns[-(len(tids) + 400):] if r["txn_id"] in ix]
        sid = self.sid_cur
        for r in rows:
            r["scheme_id"] = sid
            if kind == "laundering":
                r["label"], r["typology"] = 1, typ
            else:
                r["decoy_type"] = typ
        days = sorted(r["ts"] for r in rows)
        s = {"scheme_id": sid, "kind": kind, "typology": typ, "accounts": list(dict.fromkeys(accounts)), "txn_ids": tids,
             "n_txns": len(tids), "total_amount": round(sum(r["amount"] for r in rows), 2), "start": days[0], "end": days[-1],
             "red_flags": flags, "expected_sar": kind == "laundering", "facts": facts, "org": org,
             "evasion": evasion_level(next((o for o in self.w.orgs if o.oid == org), None)),
             "countries": list(dict.fromkeys(self.w.acct_country[a] for a in accounts if a in self.w.acct_country))}
        self.led.schemes.append(s)
        return s

    # ---------------------------------------------------------------- laundering typologies
    def structuring(self, org: Org, d0: int):
        rng = self.rng
        mule = self.pick_person("civilian", org.country if rng.random() < 0.7 else None)
        ben = self.new_shell(self.hub_country(org), org, org.members[0]) if rng.random() < 0.6 else self.pick_biz()
        lv = evasion_level(org)
        lo = {"low": 0.9, "medium": 0.8, "high": 0.55}[lv]       # high: deposits well under the reporting band
        hi = {"low": 0.99, "medium": 0.99, "high": 0.9}[lv]
        tids = []
        d = d0
        for _ in range(rng.randint(4, 8)):
            d += rng.randint(1, 2 + int(4 * org.sophistication))
            tids.append(self.led.add(self.when(d), mule.account, mule.account, rng.uniform(lo, hi) * THRESHOLD, "cash_deposit"))
        tot = sum(self._amt(t) for t in tids)
        tids.append(self.led.add(self.when(d + 10), mule.account, ben.account, tot * 0.97, "wire"))
        self.sid_cur = self.sid()
        return self.scheme("structuring", "laundering", tids, [mule.account, ben.account],
                           ["cash_deposits_just_below_threshold", "rapid_onward_wire"],
                           {"subject": mule.account, "beneficiary": ben.account}, org.oid)

    def smurfing_fan_in(self, org: Org, d0: int):
        rng = self.rng
        k = rng.randint(8, 16)
        senders = [self.pick_person("civilian", org.country if rng.random() < 0.8 else None) for _ in range(k)]
        col = self.pick_person("civilian", org.country)
        ben = self.new_shell(self.hub_country(org), org, org.members[0])
        lv = evasion_level(org)
        span = {"low": 3, "medium": 6, "high": 10}[lv]
        amt = {"low": (2000, 8500), "medium": (1200, 4000), "high": (400, 1800)}[lv]
        tids = [self.led.add(self.when(d0 + rng.uniform(0, span)), s.account, col.account, rng.uniform(*amt), "wire") for s in senders]
        tot = sum(self._amt(t) for t in tids)
        tids.append(self.led.add(self.when(d0 + span + 1), col.account, ben.account, tot * 0.96, "wire"))
        self.sid_cur = self.sid()
        return self.scheme("smurfing_fan_in", "laundering", tids, [col.account, ben.account] + [s.account for s in senders],
                           ["many_unrelated_senders", "short_window", "immediate_forwarding"],
                           {"subject": col.account, "beneficiary": ben.account, "n_senders": k}, org.oid)

    def fan_out_layering(self, org: Org, d0: int):
        rng = self.rng
        src = self.pick_biz(country=org.country) if org.country in self.w._biz_by_c else self.pick_biz()
        end = self.new_shell(self.hub_country(org), org, org.members[0])
        mids = [self.new_shell(self.hub_country(org), org, org.members[0]) if rng.random() < org.sophistication
                else self.pick_person("civilian") for _ in range(rng.randint(6, 12))]
        big = rng.uniform(60000, 200000)
        tids = [self.led.add(self.when(d0), end.account, src.account, big, "wire")]
        share = big * 0.97 / len(mids)
        for m in mids:
            tids.append(self.led.add(self.when(d0 + rng.uniform(0.2, 2)), src.account, m.account, share, "wire"))
        for m in mids:
            tids.append(self.led.add(self.when(d0 + rng.uniform(2.2, 5)), m.account, end.account, share * 0.98, "wire"))
        self.sid_cur = self.sid()
        return self.scheme("fan_out_layering", "laundering", tids, [src.account, end.account] + [m.account for m in mids],
                           ["large_inflow_split_to_many", "funds_return_to_origin_group"],
                           {"subject": src.account, "beneficiary": end.account, "n_intermediaries": len(mids)}, org.oid)

    def _variant(self, org: Org) -> bool:
        lv = evasion_level(org)
        return self.w.cfg.variants and (lv == "high" or (lv == "medium" and self.rng.random() < 0.5))

    def cycle(self, org: Org, d0: int):
        rng = self.rng
        split = self._variant(org)
        ring = [self.new_shell(self.hub_country(org), org, org.members[0]) for _ in range(rng.randint(2, 4))]
        ring += [self.pick_biz() for _ in range(rng.randint(1, 2))]
        rng.shuffle(ring)
        amt = rng.uniform(15000, 90000)
        tids, extra = [], []
        for j in range(len(ring)):
            amt *= 0.985
            a, b = ring[j], ring[(j + 1) % len(ring)]
            d = d0 + j * rng.uniform(0.5, 2)
            if split:                      # each hop goes through two intermediary accounts in parallel
                mids = [self.new_shell(self.hub_country(org), org, org.members[0]) for _ in range(2)]
                extra += mids
                for m in mids:
                    tids.append(self.led.add(self.when(d), a.account, m.account, amt / 2, "wire"))
                for m in mids:
                    tids.append(self.led.add(self.when(d + rng.uniform(0.2, 1.0)), m.account, b.account, amt / 2 * 0.995, "wire"))
            else:
                tids.append(self.led.add(self.when(d), a.account, b.account, amt, "wire"))
        self.sid_cur = self.sid()
        s = self.scheme("cycle", "laundering", tids, [b.account for b in ring] + [m.account for m in extra],
                        ["circular_flow_back_to_origin", "no_economic_purpose"] + (["hops_split_across_two_accounts"] if split else []),
                        {"subject": ring[0].account, "ring_length": len(ring)}, org.oid)
        s["variant"] = "split_hops" if split else "base"
        return s

    def rapid_pass_through(self, org: Org, d0: int):
        rng = self.rng
        mule = self.pick_person("civilian", org.country)
        src = self.pick_biz()
        dst = self.new_shell(self.hub_country(org), org, org.members[0])
        lv = evasion_level(org)
        delay = {"low": 0.3, "medium": 0.9, "high": 1.8}[lv]
        keep = {"low": 0.97, "medium": 0.93, "high": 0.88}[lv]
        dwell = self._variant(org)
        if dwell:                           # funds sit about a month before moving on
            d0 = min(d0, self.w.cfg.days - 50)
            delay = rng.uniform(28, 32)
        tids = []
        for r in range(rng.randint(2, 3) if dwell else rng.randint(3, 6)):
            x = rng.uniform(5000, 30000)
            tids.append(self.led.add(self.when(d0 + r * (3 if dwell else 4)), src.account, mule.account, x, "wire"))
            tids.append(self.led.add(self.when(d0 + r * (3 if dwell else 4) + delay), mule.account, dst.account, x * keep, "wire"))
        self.sid_cur = self.sid()
        s = self.scheme("rapid_pass_through", "laundering", tids, [mule.account, src.account, dst.account],
                        ["funds_forwarded_within_hours" if not dwell else "funds_held_about_a_month_then_forwarded",
                         "pass_through_ratio_over_0.9"],
                        {"subject": mule.account, "beneficiary": dst.account}, org.oid)
        s["variant"] = "long_dwell" if dwell else "base"
        return s

    def trade_over_invoicing(self, org: Org, d0: int):
        rng = self.rng
        buyer = self.pick_biz("import_export", org.country) if any(
            b.sector == "import_export" and b.country == org.country for b in self.w.businesses) else self.pick_biz("import_export")
        seller = self.new_shell(self.hub_country(org), org, org.members[0])
        bench = rng.uniform(8000, 20000)
        mult = rng.uniform(3, 5)
        tids = [self.led.add(self.when(d0 + j * 2), buyer.account, seller.account, bench * mult, "wire") for j in range(rng.randint(2, 4))]
        self.sid_cur = self.sid()
        return self.scheme("trade_over_invoicing", "laundering", tids, [buyer.account, seller.account],
                           ["invoice_value_far_above_benchmark"],
                           {"subject": buyer.account, "beneficiary": seller.account, "benchmark_unit_value": round(bench, 2)}, org.oid)

    # ---------------------------------------------------------------- twin-only typologies
    def _trade_parties(self, org):
        buyer = self.pick_biz("import_export", org.country) if any(
            b.sector == "import_export" and b.country == org.country for b in self.w.businesses) else self.pick_biz("import_export")
        return buyer, self.new_shell(self.hub_country(org), org, org.members[0])

    def trade_under_invoicing(self, org: Org, d0: int):
        """Goods invoiced far below market value (customs/value-transfer abuse); the balance moves outside the bank."""
        rng = self.rng
        buyer, seller = self._trade_parties(org)
        bench = rng.uniform(8000, 20000)
        mult = rng.uniform(0.15, 0.40)
        tids = [self.led.add(self.when(d0 + j * 2), buyer.account, seller.account, bench * mult, "wire") for j in range(rng.randint(2, 4))]
        self.sid_cur = self.sid()
        return self.scheme("trade_under_invoicing", "laundering", tids, [buyer.account, seller.account], ["invoice_value_far_below_benchmark"],
                           {"subject": buyer.account, "beneficiary": seller.account, "benchmark_unit_value": round(bench, 2), "price_multiple": round(mult, 3)}, org.oid)

    def phantom_shipment(self, org: Org, d0: int):
        """Payment for goods that were never shipped; transport documents are absent or invalid."""
        rng = self.rng
        buyer, seller = self._trade_parties(org)
        bench = rng.uniform(15000, 40000)
        tids = [self.led.add(self.when(d0 + j * 3), buyer.account, seller.account, bench * rng.uniform(0.95, 1.05), "wire") for j in range(rng.randint(1, 3))]
        self.sid_cur = self.sid()
        return self.scheme("phantom_shipment", "laundering", tids, [buyer.account, seller.account], ["no_transport_document", "invalid_vessel_identifier"],
                           {"subject": buyer.account, "beneficiary": seller.account, "benchmark_unit_value": round(bench, 2), "no_shipment": True}, org.oid)

    def multiple_invoicing(self, org: Org, d0: int):
        """One shipment, one invoice, paid several times to different beneficiary accounts."""
        rng = self.rng
        buyer, seller = self._trade_parties(org)
        sellers = [seller] + [self.new_shell(self.hub_country(org), org, org.members[0]) for _ in range(rng.randint(1, 2))]
        bench = rng.uniform(10000, 25000)
        amt = bench * rng.uniform(0.97, 1.03)
        tids = [self.led.add(self.when(d0 + j), buyer.account, sl.account, amt, "wire") for j, sl in enumerate(sellers)]
        self.sid_cur = self.sid()
        return self.scheme("multiple_invoicing", "laundering", tids, [buyer.account] + [sl.account for sl in sellers], ["same_invoice_paid_to_several_accounts"],
                           {"subject": buyer.account, "beneficiary": seller.account, "benchmark_unit_value": round(bench, 2), "n_payments": len(tids)}, org.oid)

    def shell_layering(self, org: Org, d0: int):
        rng = self.rng
        origin = self.pick_biz(country=org.country) if org.country in self.w._biz_by_c else self.pick_biz()
        chain = []
        for _ in range(rng.randint(3, 5 + int(2 * org.sophistication))):
            chain.append(self.new_shell(self.hub_country(org), org, org.members[0]))
        amt = rng.uniform(80000, 400000)
        tids, prev, d = [], origin, d0
        for sh in chain:
            d += rng.uniform(0.3, 2)
            tids.append(self.led.add(self.when(d), prev.account, sh.account, amt, "wire"))
            prev, amt = sh, amt * rng.uniform(0.96, 0.995)
        final = self.pick_person("civilian", org.country)
        tids.append(self.led.add(self.when(d + 2), prev.account, final.account, amt, "wire"))
        self.sid_cur = self.sid()
        return self.scheme("shell_layering", "laundering", tids, [origin.account] + [c.account for c in chain] + [final.account],
                           ["chain_of_newly_formed_shells", "multi_jurisdiction_hops", "nominee_ownership"],
                           {"subject": chain[0].account, "beneficiary": final.account, "hops": len(chain)}, org.oid)

    def mule_app_scam(self, org: Org, d0: int):
        rng = self.rng
        mule = self.pick_person("civilian", org.country)
        victims = [self.pick_person("civilian", rng.choice([org.country, None])) for _ in range(rng.randint(5, 12))]
        tids = [self.led.add(self.when(d0 + rng.uniform(0, 3), False), v.account, mule.account,
                             rng.uniform(300, 5000), "wire" if v.country != mule.country else "ACH") for v in victims]
        tot = sum(self._amt(t) for t in tids)
        out = self.new_shell(self.hub_country(org), org, org.members[0])
        tids.append(self.led.add(self.when(d0 + 3.6), mule.account, out.account, tot * 0.6, "wire"))
        tids.append(self.led.add(self.when(d0 + 3.8), mule.account, mule.account, tot * 0.3, "cash_withdrawal"))
        self.sid_cur = self.sid()
        return self.scheme("mule_app_scam", "laundering", tids, [mule.account, out.account] + [v.account for v in victims],
                           ["many_victim_payments_in_short_window", "immediate_cashout_and_onward_wire", "mule_account"],
                           {"subject": mule.account, "beneficiary": out.account, "n_victims": len(victims)}, org.oid)

    def sanctions_evasion(self, org: Org, d0: int):
        rng = self.rng
        w = self.w
        sanct = [x for x in w.watch if x["type"] == "entity"] or w.watch
        owner = rng.choice(sanct)
        c1, c2 = self.hub_country(org), self.hub_country(org)
        f1 = self.new_shell(c1, org, org.members[0], opened=d0 - rng.randint(15, 90))
        f2 = self.new_shell(c2, org, org.members[0], opened=d0 - rng.randint(15, 90))
        buyer = self.pick_biz("import_export")
        for f in (f1, f2):
            w.ownership.append({"owner": f"WATCH:{owner['watch_id']}", "owned": w.acct_owner[f.account], "share": 0.0,
                                "kind": "hidden_control", "org": org.oid})
        amt = round(rng.uniform(40, 400), 0) * 1000
        tids = [self.led.add(self.when(d0), buyer.account, f1.account, amt, "wire"),
                self.led.add(self.when(d0 + rng.uniform(0.5, 3)), f1.account, f2.account, amt * 0.99, "wire")]
        sc_c = owner["country"] if owner["country"] in w.js and w.js[owner["country"]].banks else rng.choice(self.high)
        rec = self.new_shell(sc_c, org, org.members[0])
        tids.append(self.led.add(self.when(d0 + rng.uniform(3, 6)), f2.account, rec.account, amt * 0.98, "wire"))
        self.sid_cur = self.sid()
        return self.scheme("sanctions_evasion", "laundering", tids, [buyer.account, f1.account, f2.account, rec.account],
                           ["front_companies_in_transshipment_hubs", "round_value_trade_payments",
                            "controller_on_sanctions_list", "recently_incorporated_counterparties"],
                           {"subject": f1.account, "beneficiary": rec.account, "controller_watch_id": owner["watch_id"],
                            "transshipment": [c1, c2]}, org.oid)

    def cash_commingling(self, org: Org, d0: int):
        rng = self.rng
        cands = [b for b in self.w.businesses if b.cash_share > 0.4 and not b.shell and b.account not in self.used]
        b = rng.choice(cands) if cands else self.pick_biz()
        self.used.add(b.account)
        tids = []
        for wk in range(rng.randint(5, 9)):
            tids.append(self.led.add(self.when(d0 + wk * 3), b.account, b.account,
                                     b.revenue * b.cash_share / 4.3 * rng.uniform(3, 6), "cash_deposit"))
        tot = sum(self._amt(t) for t in tids)
        ben = self.new_shell(self.hub_country(org), org, org.members[0])
        tids.append(self.led.add(self.when(d0 + 25), b.account, ben.account, tot * 0.8, "wire"))
        self.sid_cur = self.sid()
        return self.scheme("cash_commingling", "laundering", tids, [b.account, ben.account],
                           ["cash_deposits_far_above_sector_norm", "onward_wire_to_offshore_shell"],
                           {"subject": b.account, "beneficiary": ben.account}, org.oid)

    # ---------------------------------------------------------------- benign look-alikes
    def payroll_fan_out(self, d0):
        emp = self.pick_biz()
        staff = [self.pick_person() for _ in range(self.rng.randint(8, 14))]
        bonus = self.rng.random() < 0.5
        tids = [self.led.add(self.when(d0), emp.account, s.account, self.rng.uniform(5000, 9000) if bonus else s.income, "ACH") for s in staff]
        self.sid_cur = self.sid()
        return self.scheme("payroll_fan_out", "benign_lookalike", tids, [emp.account] + [s.account for s in staff], [], {"subject": emp.account})

    def rent_fan_in(self, d0):
        ll = self.pick_person()
        ten = [self.pick_person() for _ in range(self.rng.randint(8, 14))]
        big = self.rng.random() < 0.5
        tids = [self.led.add(self.when(d0 + self.rng.uniform(0, 2)), t.account, ll.account,
                             self.rng.uniform(2000, 4500) if big else self.rng.uniform(700, 1400), "ACH") for t in ten]
        self.sid_cur = self.sid()
        return self.scheme("rent_fan_in", "benign_lookalike", tids, [ll.account] + [t.account for t in ten], [], {"subject": ll.account})

    def charity_fan_in(self, d0):
        ch = self.pick_biz("consulting")
        donors = [self.pick_person() for _ in range(self.rng.randint(10, 25))]
        tids = [self.led.add(self.when(d0 + self.rng.uniform(0, 5), False), p.account, ch.account, self.rng.uniform(20, 400), "wire") for p in donors]
        self.sid_cur = self.sid()
        return self.scheme("charity_fan_in", "benign_lookalike", tids, [ch.account] + [p.account for p in donors], [], {"subject": ch.account})

    def cash_intensive_business(self, d0):
        cands = [b for b in self.w.businesses if b.cash_share > 0.4 and not b.shell]
        b = self.rng.choice(cands)
        tids = [self.led.add(self.when(d0 + j), b.account, b.account, self.rng.uniform(1500, 9500), "cash_deposit") for j in range(self.rng.randint(5, 12))]
        self.sid_cur = self.sid()
        return self.scheme("cash_intensive_business", "benign_lookalike", tids, [b.account], [], {"subject": b.account})

    def seasonal_cash_peak(self, d0):
        cands = [b for b in self.w.businesses if b.cash_share > 0.4 and not b.shell]
        b = self.rng.choice(cands)
        tids = [self.led.add(self.when(d0 + wk * 3), b.account, b.account, b.revenue * b.cash_share / 4.3 * self.rng.uniform(1.4, 2.0), "cash_deposit")
                for wk in range(self.rng.randint(5, 9))]
        self.sid_cur = self.sid()
        return self.scheme("seasonal_cash_peak", "benign_lookalike", tids, [b.account], [], {"subject": b.account})

    def reimbursement_round_trip(self, d0):
        a, b = self.pick_person(), self.pick_person()
        x = self.rng.uniform(500, 3000)
        tids = [self.led.add(self.when(d0), a.account, b.account, x, "ACH"), self.led.add(self.when(d0 + 3), b.account, a.account, x, "ACH")]
        self.sid_cur = self.sid()
        return self.scheme("reimbursement_round_trip", "benign_lookalike", tids, [a.account, b.account], [], {"subject": a.account})

    def genuine_trade_payment(self, d0):
        buyer = self.pick_biz("import_export")
        seller = self.pick_biz()
        bench = self.rng.uniform(8000, 20000)
        tids = [self.led.add(self.when(d0 + j * 2), buyer.account, seller.account, bench * self.rng.uniform(0.95, 1.1), "wire")
                for j in range(self.rng.randint(2, 4))]
        self.sid_cur = self.sid()
        return self.scheme("genuine_trade_payment", "benign_lookalike", tids, [buyer.account, seller.account], [],
                           {"subject": buyer.account, "beneficiary": seller.account, "benchmark_unit_value": round(bench, 2)})

    def _amt(self, tid: str) -> float:
        return next(r["amount"] for r in reversed(self.led.txns) if r["txn_id"] == tid)


def make_orgs(w: World, rng: random.Random, n: int) -> list[Org]:
    orgs = []
    sources = [k for k, j in w.js.items() if j.banks and w._by_c.get(k)]
    wts = [w.js[k].exposure + 0.2 for k in sources]
    for i in range(n):
        c = _wchoice(rng, sources, wts)
        mem = [p.pid for p in rng.sample(w._by_c[c], min(3, len(w._by_c[c])))]
        for pid in mem:
            w._pid[pid].role, w._pid[pid].org = "org_member", f"O{i + 1:03d}"
        typs = rng.sample(ALL_TYPOLOGIES, rng.randint(2, 4))
        orgs.append(Org(f"O{i + 1:03d}", c, mem, typs, round(rng.random(), 2)))
    w.orgs = orgs
    return orgs


def run_crime(w: World, monitor=None) -> Sim:
    cfg, rng = w.cfg, random.Random(f"{w.cfg.seed}:plan")
    sim = Sim(w)
    n_laund = max(len(ALL_TYPOLOGIES), round(cfg.laundering_per_1000 * cfg.n_persons / 1000))
    orgs = make_orgs(w, rng, max(3, cfg.n_persons // 500))
    span = max(20, cfg.days - 25)
    plan = []
    # round-robin so every typology is represented; org drawn from those with the typology in their portfolio
    atk = cfg.attack
    if atk:                                            # attacker strategy (PSRO): typology mix and sophistication are the attacker's choice
        arng = random.Random(f"{cfg.seed}:attack")
        tw = [max(0.0, float(atk.get("weights", {}).get(t, 0.0))) for t in ALL_TYPOLOGIES]
        tw = tw if sum(tw) > 0 else [1.0] * len(tw)
        for o in orgs:
            o.sophistication = float(atk.get("soph", o.sophistication))
        for i in range(n_laund):
            typ = arng.choices(ALL_TYPOLOGIES, tw)[0]
            plan.append((typ, arng.choice(orgs)))
    for i in range(0 if atk else n_laund):
        typ = ALL_TYPOLOGIES[i % len(ALL_TYPOLOGIES)]
        plan.append((typ, rng.choice([o for o in orgs if typ in o.typologies] or orgs)))
    n_evade = min(cfg.sanction_evasion, max(1, n_laund // 6))
    days0 = [rng.randint(10, span) for _ in plan]
    extra = [(rng.choice(orgs), rng.randint(10, span)) for _ in range(max(0, n_evade - sum(1 for t, _ in plan if t == "sanctions_evasion")))]
    if cfg.adaptive:                                   # organisations learn their evasion style from a monitor's alerts, epoch by epoch
        from .adaptation import run_epochs
        items = [(d, typ, org) for (typ, org), d in zip(plan, days0)] + [(d, "!sanctions_evasion", org) for org, d in extra]
        run_epochs(w, sim, items, orgs, span, cfg.adaptive_epochs, monitor)
    else:
        for (typ, org), d0 in zip(plan, days0):
            getattr(sim, typ)(org, d0)
        for org, d0 in extra:
            sim.sanctions_evasion(org, d0)
    n_decoy = round(n_laund * cfg.decoys_per_laundering)
    for i in range(n_decoy):
        getattr(sim, DECOYS[i % len(DECOYS)])(rng.randint(10, span))
    return sim
