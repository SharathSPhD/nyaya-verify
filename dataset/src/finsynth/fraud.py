"""Card/account fraud: behavioural baseline, fraud scenarios, legitimate look-alikes (travel)."""
from __future__ import annotations

import random

from . import common as C

MCC = [5411, 5812, 5541, 5732, 4111, 5912, 5311, 7011]


def build(rng: random.Random, n_cards: int, days: int = 30, per_scn: int = 20) -> dict:
    cards = [{"card_id": f"K{i + 1:06d}", "home_country": rng.choice(C.COUNTRIES["A"]), "device_id": f"D{i + 1:06d}",
              "avg_ticket": C.lognormal(rng, 40, 0.4)} for i in range(n_cards)]
    tx, n = [], 0

    def add(card, day, amt, mcc, country, ch, dev, **lab):
        nonlocal n
        n += 1
        tx.append({"txn_id": f"F{n:08d}", "ts": C.ts(day), "card_id": card["card_id"], "mcc": mcc, "amount": round(amt, 2), "country": country,
                   "channel": ch, "device_id": dev, "label": 0, "fraud_type": "", "scenario_id": "", "decoy_type": "", **lab})
        return n

    for c in cards:
        for _ in range(rng.randint(8, 25)):
            add(c, C.rand_time(rng, rng.randrange(days), False), C.lognormal(rng, c["avg_ticket"], 0.7), rng.choice(MCC), c["home_country"],
                rng.choice(["pos", "pos", "cnp"]), c["device_id"])
    free = list(cards); rng.shuffle(free)
    scen, k = [], 0

    def new(kind, card, idx, lab, **extra):
        nonlocal k
        k += 1
        scen.append({"scenario_id": f"FS{k:05d}", "kind": kind, "card_id": card["card_id"], "txn_idx": idx, "label": lab, **extra})
        return f"FS{k:05d}"

    for _ in range(per_scn):   # card testing: burst of tiny online charges then one large
        c = free.pop(); d0 = rng.randrange(days - 2); dev = f"D9{rng.randrange(10**5):05d}"
        idx = [add(c, d0 + j * 0.003, rng.uniform(0.5, 2.0), 5732, "US", "cnp", dev) for j in range(rng.randint(6, 12))]
        idx.append(add(c, d0 + 0.05, rng.uniform(400, 900), 5732, "US", "cnp", dev))
        sid = new("card_testing", c, idx, 1)
        for t in tx:
            if int(t["txn_id"][1:]) in idx: t.update(label=1, fraud_type="card_testing", scenario_id=sid)
    for _ in range(per_scn):   # account takeover: new device, foreign country, high value, cash-out MCC
        c = free.pop(); d0 = rng.randrange(days - 2); dev = f"D8{rng.randrange(10**5):05d}"
        idx = [add(c, d0 + j * 0.02, rng.uniform(800, 2500), rng.choice([4829, 6051]), rng.choice(C.COUNTRIES["C"]), "cnp", dev) for j in range(rng.randint(2, 5))]
        sid = new("account_takeover", c, idx, 1)
        for t in tx:
            if int(t["txn_id"][1:]) in idx: t.update(label=1, fraud_type="account_takeover", scenario_id=sid)
    for _ in range(per_scn):   # impossible travel: two pos swipes in distant countries within an hour
        c = free.pop(); d0 = rng.randrange(days - 2)
        far = rng.choice([x for x in C.COUNTRIES["B"]])
        idx = [add(c, d0 + 0.3, rng.uniform(30, 200), 5411, c["home_country"], "pos", c["device_id"]), add(c, d0 + 0.33, rng.uniform(100, 600), 5311, far, "pos", c["device_id"])]
        sid = new("impossible_travel", c, idx, 1)
        for t in tx:
            if int(t["txn_id"][1:]) == idx[1]: t.update(label=1, fraud_type="impossible_travel", scenario_id=sid)
    for _ in range(per_scn * 2):   # decoy: legitimate holiday abroad, many foreign txns, known device
        c = free.pop(); d0 = rng.randrange(days - 8); ctry = rng.choice(C.COUNTRIES["A"] + C.COUNTRIES["B"])
        idx = [add(c, d0 + j * 0.5, C.lognormal(rng, 60, 0.6), rng.choice([7011, 5812, 4111]), ctry, "pos", c["device_id"]) for j in range(rng.randint(6, 14))]
        sid = new("legit_travel", c, idx, 0)
        for t in tx:
            if int(t["txn_id"][1:]) in idx: t.update(decoy_type="legit_travel", scenario_id=sid)
    for _ in range(per_scn):   # decoy: large one-off purchase
        c = free.pop(); idx = [add(c, rng.randrange(days) + 0.5, rng.uniform(1500, 4000), 5732, c["home_country"], "pos", c["device_id"])]
        sid = new("legit_large_purchase", c, idx, 0)
        for t in tx:
            if int(t["txn_id"][1:]) in idx: t.update(decoy_type="legit_large_purchase", scenario_id=sid)
    tx.sort(key=lambda t: t["ts"])
    return {"cards": cards, "txns": tx, "scenarios": scen}
