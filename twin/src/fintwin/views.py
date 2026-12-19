"""Read models over a World for the API and frontend (aggregates only; no raw personal-looking fields)."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime

from .model import EPOCH


def _day(t: dict) -> int:
    return (datetime.fromisoformat(t["ts"]) - EPOCH).days


def summary(w) -> dict:
    led = w.led
    return {"seed": w.cfg.seed, "days": w.cfg.days, "persons": len(w.persons), "businesses": len(w.businesses),
            "banks": len(w.banks), "orgs": len(w.orgs), "jurisdictions": len(w.js), "transactions": len(led.txns),
            "schemes": Counter(s["kind"] for s in led.schemes), "typologies": Counter(s["typology"] for s in led.schemes if s["kind"] == "laundering"),
            "decoys": Counter(s["typology"] for s in led.schemes if s["kind"] != "laundering"),
            "illicit_share": round(sum(t["label"] for t in led.txns) / max(1, len(led.txns)), 5),
            "watchlist": len(w.watch), "screening_alerts": len(w.screening["alerts"]), "fraud_txns": len(w.fraud["txns"]),
            "open_data": w.provenance}


def jurisdictions(w) -> list[dict]:
    pop, volo, voli, ill = Counter(), Counter(), Counter(), Counter()
    for p in w.persons:
        pop[p.country] += 1
    for t in w.led.txns:
        if t["src_account"] == t["dst_account"]:
            continue
        volo[t["src_country"]] += t["amount"]
        voli[t["dst_country"]] += t["amount"]
        if t["label"]:
            ill[t["src_country"]] += t["amount"]
            ill[t["dst_country"]] += t["amount"]
    orgs = Counter(o.country for o in w.orgs)
    out = []
    for k, j in sorted(w.js.items()):
        d = j.public()
        d.update({"agents": pop[k], "banks": len(j.banks), "out_value": round(volo[k]), "in_value": round(voli[k]),
                  "illicit_touch_value": round(ill[k]), "orgs_based": orgs[k]})
        out.append(d)
    return out


def flows(w, illicit: bool = False, top: int = 400) -> list[dict]:
    agg = defaultdict(lambda: [0.0, 0, 0.0])
    for t in w.led.txns:
        a, b = t["src_country"], t["dst_country"]
        if a == b or (illicit and not t["label"]):
            continue
        r = agg[(a, b)]
        r[0] += t["amount"]
        r[1] += 1
        r[2] += t["amount"] if t["label"] else 0
    rows = [{"src": a, "dst": b, "value": round(v[0]), "count": v[1], "illicit_value": round(v[2])} for (a, b), v in agg.items()]
    rows.sort(key=lambda r: -(r["illicit_value"] if illicit else r["value"]))
    return rows[:top]


def timeline(w) -> dict:
    n = w.cfg.days
    v, i = [0.0] * (n + 1), [0.0] * (n + 1)
    for t in w.led.txns:
        d = min(n, max(0, _day(t)))
        v[d] += t["amount"]
        if t["label"]:
            i[d] += t["amount"]
    fr = [0] * (n + 1)
    for t in w.fraud["txns"]:
        if t["label"]:
            fr[min(n, max(0, _day(t)))] += 1
    return {"days": n, "value": [round(x) for x in v], "illicit_value": [round(x) for x in i], "fraud_events": fr}


def schemes(w, typology=None, kind=None, limit=200) -> list[dict]:
    out = []
    for s in w.led.schemes:
        if (typology and s["typology"] != typology) or (kind and s["kind"] != kind):
            continue
        out.append({"scheme_id": s["scheme_id"], "kind": s["kind"], "typology": s["typology"], "start": s["start"], "end": s["end"],
                    "n_txns": s["n_txns"], "total_amount": s["total_amount"], "countries": s.get("countries", []),
                    "red_flags": s["red_flags"], "org": s.get("org", "")})
        if len(out) >= limit:
            break
    return out


def scheme_graph(w, scheme_id: str) -> dict | None:
    s = next((x for x in w.led.schemes if x["scheme_id"] == scheme_id), None)
    if not s:
        return None
    ix = {t["txn_id"]: t for t in w.led.txns}
    own = {a: w.acct_owner.get(a) for a in s["accounts"]}
    seg = {a["account_id"]: a["segment"] for a in w.led.accounts}
    nodes = [{"id": a, "country": w.acct_country.get(a), "segment": seg.get(a), "role": ("subject" if a == s["facts"].get("subject") else
             "beneficiary" if a == s["facts"].get("beneficiary") else "other")} for a in s["accounts"]]
    edges = [{"txn_id": t, "src": ix[t]["src_account"], "dst": ix[t]["dst_account"], "amount": ix[t]["amount"], "ts": ix[t]["ts"],
              "format": ix[t]["payment_format"]} for t in s["txn_ids"] if ix[t]["src_account"] != ix[t]["dst_account"]]
    cust = set(own.values())
    ownership = [o for o in w.ownership if o["owned"] in cust or o["owner"] in cust]
    return {"scheme": {k: v for k, v in s.items() if k not in ("txn_ids",)}, "nodes": nodes, "edges": edges, "ownership": ownership}
