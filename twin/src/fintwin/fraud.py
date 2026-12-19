"""Card-fraud world: baseline cardholder behaviour from the twin's persons, fraud scenarios and legitimate look-alikes."""
from __future__ import annotations

import random

from .geo import haversine
from .model import lognormal, ts
from .world import World, _poisson

MCC = [5411, 5812, 5541, 5732, 5651, 4111, 5999, 5912, 5814]
FRAUD_KINDS = ["card_testing", "account_takeover", "impossible_travel"]
DECOY_KINDS = ["legit_travel", "legit_large_purchase"]


def build_fraud(w: World) -> dict:
    rng = random.Random(f"{w.cfg.seed}:fraud")
    days = w.cfg.days
    cards, tx = [], []
    holders = [p for p in w.persons if p.card]

    def add(card, day, amt, mcc, country, ch, dev, **lab):
        n = len(tx) + 1
        tx.append({"txn_id": f"F{n:08d}", "ts": ts(day), "card_id": card["card_id"], "mcc": mcc, "amount": round(amt, 2),
                   "country": country, "channel": ch, "device_id": dev, "label": 0, "fraud_type": "", "scenario_id": "",
                   "decoy_type": "", **lab})
        return len(tx) - 1

    for p in holders:
        cards.append({"card_id": p.card, "home_country": p.country, "device_id": p.device,
                      "avg_ticket": round(max(8.0, p.income * 0.012), 2)})
    cd = {c["card_id"]: c for c in cards}
    for c in cards:
        for _ in range(_poisson(rng, 0.15 * days)):
            add(c, rng.uniform(0, days), lognormal(rng, c["avg_ticket"], 0.7), rng.choice(MCC), c["home_country"],
                rng.choice(["pos", "pos", "cnp"]), c["device_id"])
    free = list(cards)
    rng.shuffle(free)
    scen = []
    js = w.js
    far_pool = [k for k, j in js.items() if j.banks]

    def far_country(home):
        h = js[home]
        cands = [k for k in far_pool if haversine(h.lat, h.lon, js[k].lat, js[k].lon) >= 4500]
        return rng.choice(cands) if cands else rng.choice(far_pool)

    def new(kind, card, idx, lab):
        scen.append({"scenario_id": f"FS{len(scen) + 1:05d}", "kind": kind, "card_id": card["card_id"],
                     "txn_idx": [tx[i]["txn_id"] for i in idx], "label": lab})
        for i in idx:
            tx[i]["scenario_id"] = scen[-1]["scenario_id"]
            if lab:
                tx[i]["label"], tx[i]["fraud_type"] = 1, kind
            else:
                tx[i]["decoy_type"] = kind
        return scen[-1]["scenario_id"]

    kinds = FRAUD_KINDS + DECOY_KINDS
    for k in range(w.cfg.fraud_scenarios):
        if not free:
            break
        kind = kinds[k % len(kinds)]
        c = free.pop()
        home = c["home_country"]
        d0 = rng.uniform(15, days - 3)
        avg = c["avg_ticket"]
        if kind == "card_testing":
            dev = f"D9{rng.randrange(10**5):05d}"
            idx = [add(c, d0 + j * 0.003, rng.uniform(0.5, 2.0), 5732, far_country(home) if rng.random() < 0.3 else "US", "cnp", dev)
                   for j in range(rng.randint(6, 12))]
            idx.append(add(c, d0 + 0.05, rng.uniform(40, 90) * avg / 10 + 200, 5732, "US", "cnp", dev))
            new(kind, c, idx, 1)
        elif kind == "account_takeover":
            dev = f"D8{rng.randrange(10**5):05d}"
            cc = far_country(home) if rng.random() < 0.7 else home
            idx = [add(c, d0 + j * 0.02, avg * rng.uniform(6, 14), rng.choice([5732, 5944, 4829]), cc, "cnp", dev)
                   for j in range(rng.randint(1, 3))]
            new(kind, c, idx, 1)
        elif kind == "impossible_travel":
            add(c, d0 - rng.uniform(0.04, 0.08), lognormal(rng, avg, 0.5), rng.choice(MCC), home, "pos", c["device_id"])
            cc = far_country(home)
            idx = [add(c, d0 + j * 0.01, lognormal(rng, avg, 0.5) * 2, rng.choice(MCC), cc, "pos", c["device_id"]) for j in range(rng.randint(1, 2))]
            new(kind, c, idx, 1)
        elif kind == "legit_travel":
            add(c, d0 - rng.uniform(1.2, 3.0), lognormal(rng, avg, 0.5), rng.choice(MCC), home, "pos", c["device_id"])
            cc = far_country(home)
            idx = [add(c, d0 + j * 0.2, lognormal(rng, avg, 0.5), rng.choice(MCC), cc, "pos", c["device_id"]) for j in range(rng.randint(2, 4))]
            new(kind, c, idx, 0)
        else:
            idx = [add(c, d0, avg * rng.uniform(6, 10), rng.choice([5732, 5944, 5712]), home, "pos", c["device_id"])]
            new(kind, c, idx, 0)
    tx.sort(key=lambda r: r["ts"])
    pos = {r["txn_id"]: i for i, r in enumerate(tx)}
    for sc in scen:
        sc["txn_idx"] = [pos[t] for t in sc["txn_idx"]]
    return {"cards": cards, "txns": tx, "scenarios": scen}
