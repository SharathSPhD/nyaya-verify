"""Ecosystem layer: banks with BICs and correspondent relationships, addresses, KYC attributes, corporate ownership and UBOs,
payment rails and currencies, Swift/ISO 20022 messages for cross-border wires, and trade documents with unit-value pricing.

Derived deterministically from the simulated world (after baseline and crime), so ledger and labels are untouched. Crime
scenarios are NOT given special treatment here: risk ratings, rails, messages and invoices follow the same rules for every
transaction, except that trade_over_invoicing invoices carry the scheme's own price multiple (that is the typology)."""
from __future__ import annotations

import hashlib
import math
import random
import uuid
import zlib
from collections import Counter, defaultdict

from . import messages as M
from .names import _word
from .refdata import (CLEARING, FX_EUR, HS, INCOTERM_TO_FOB, INCOTERM_W, INSTANT, INSTANT_LIMITS_EUR, PAY_METHOD_W, RTGS, ZERO_DEC, DD_RAIL, ccy_of)

_L = "ABCDEFGHJKLMNPQRSTUVWXYZ"
TRADE_TYPOLOGIES = ("trade_over_invoicing", "trade_under_invoicing", "genuine_trade_payment", "phantom_shipment", "multiple_invoicing")


def _rng(w, tag):
    return random.Random(f"{w.cfg.seed}:eco:{tag}")


def _pick(rng, pairs):
    return rng.choices([a for a, _ in pairs], [b for _, b in pairs])[0]


def _day(ts: str) -> str:
    return ts[:10]


# ------------------------------------------------------------------ banks, BICs, correspondents
def build_banks(w):
    rng = _rng(w, "banks")
    rows = []
    seen = set()
    for b in w.banks:
        while True:
            code = "".join(rng.choice(_L) for _ in range(4))
            loc = rng.choice("23456789ABCDEFGHJKLMNPQRSTUVWXYZ") + "0"           # second char 0 = Swift test BIC (not routable)
            bic = f"{code}{w.js[b['country']].iso2}{loc}"
            if bic not in seen:
                seen.add(bic)
                break
        b["bic"] = bic
        migrated = w.js[b["country"]].tier != "C" or rng.random() < 0.5            # most banks send ISO 20022 after coexistence ended 22 Nov 2025
        b["mx_native"] = migrated
        rows.append({"bank_id": b["bank_id"], "bic": bic, "country": b["country"], "size": round(b["size"], 3), "screening_quality": b["screening_quality"],
                     "iso20022_native": int(migrated), "synthetic_test_bic": 1})
    by_c = defaultdict(list)
    for b in w.banks:
        by_c[b["country"]].append(b)
    corr = []
    fallback = [b for b in w.banks if w.js[b["country"]].hub] or w.banks
    for b in w.banks:
        for ccy in sorted({ccy_of(b["country"]), "USD", "EUR"}):
            home = CLEARING.get(ccy)
            if home == b["country"] or home is None:
                continue
            pool = [x for x in by_c.get(home, []) if x is not b] or [x for x in fallback if x is not b]
            c = pool[int(hashlib.md5(f"{b['bank_id']}{ccy}".encode()).hexdigest(), 16) % len(pool)]
            corr.append({"respondent_bic": b["bic"], "correspondent_bic": c["bic"], "currency": ccy, "nostro_account": f"XX00NOST{len(corr) + 1:010d}",
                         "rma": 1, "cbddq_year": 2024 + int(rng.random() * 3), "payable_through": int(rng.random() < 0.04),
                         "nested": int(rng.random() < 0.03), "respondent_country_tier": w.js[b["country"]].tier})
    w.eco_banks, w.eco_corr = rows, corr
    w._corr = {(r["respondent_bic"], r["currency"]): r["correspondent_bic"] for r in corr}
    w._bank_by_id = {b["bank_id"]: b for b in w.banks}


# ------------------------------------------------------------------ addresses and KYC
def build_kyc(w):
    rng = _rng(w, "kyc")
    cust_of = {a["account_id"]: a["customer_id"] for a in w.led.accounts}
    town_pool = {}

    def towns(c):
        if c not in town_pool:
            r = random.Random(f"{w.cfg.seed}:towns:{c}")
            pre, suf = (["bor", "vel", "mar", "ka", "li", "sten", "dor", "an"], ["burg", "ton", "ville", "stad", "polis", "grad", "ia"])
            town_pool[c] = [_word(r, pre, suf, 1) for _ in range(max(3, min(60, int(math.log10(max(w.js[c].pop, 1e4)) ** 3 / 8))))]
        return town_pool[c]
    formation = {c: [f"Suite {rng.randint(100, 900)}, {rng.randint(1, 99)} {_word(rng, ['bor', 'ka', 'mar'], ['dock', 'quay', 'gate'], 1)} Plaza" for _ in range(3)] for c in w.js if w.js[c].hub or w.js[c].tier == "C"}

    def address(c, shared_p=0.0):
        t = rng.choice(towns(c))
        if shared_p and c in formation and rng.random() < shared_p:
            return {"street": rng.choice(formation[c]), "town": t if False else towns(c)[0], "postcode": f"{zlib.crc32(c.encode()) % 90000 + 10000:05d}", "country": c, "shared_registered_address": 1}
        return {"street": f"{rng.randint(1, 199)} {_word(rng, ['bor', 'vel', 'mar', 'ka', 'li'], ['street', 'road', 'lane', 'avenue'], 1)}",
                "town": t, "postcode": f"{rng.randint(10000, 99999)}", "country": c, "shared_registered_address": 0}
    addr_rows, kyc_rows = [], []
    w._addr = {}
    for p in w.persons:
        a = address(p.country)
        cid = cust_of[p.account]
        w._addr[cid] = a
        addr_rows.append({"customer_id": cid, **a})
        j = w.js[p.country]
        pep = rng.random() < (0.002 + 0.006 * (j.tier != "A") + 0.01 * (j.tier == "C"))
        score = (0, 1, 2)["ABC".index(j.tier)] + (2 if pep else 0)
        kyc_rows.append({"customer_id": cid, "party_type": "individual", "country": p.country, "pep": int(pep), "occupation": rng.choice(["employee", "self_employed", "student", "retired", "public_official" if pep else "professional"]),
                         "source_of_funds": rng.choice(["salary", "savings", "pension", "business_income", "inheritance"]), "expected_monthly_turnover": round(p.income * 1.2, 2),
                         "channel": rng.choices(["branch", "online", "agent"], [0.35, 0.55, 0.10])[0], "_score": score, "high_risk_sector": 0, "foreign_ubo": 0})
    for b in w.businesses:
        cid = cust_of[b.account]
        shared_p = 0.40 if b.shell else 0.15            # virtual offices and formation-agent addresses are common among lawful small firms too
        a = address(b.country, shared_p)
        w._addr[cid] = a
        addr_rows.append({"customer_id": cid, **a})
        j = w.js[b.country]
        cash_i = b.cash_share >= 0.4
        score = ("ABC".index(j.tier)) + int(cash_i) + int(a["shared_registered_address"]) + int(b.sector in ("import_export", "real_estate") and j.tier != "A")
        kyc_rows.append({"customer_id": cid, "party_type": "company", "country": b.country, "pep": 0, "occupation": b.sector, "source_of_funds": "trading_income",
                         "expected_monthly_turnover": round(b.revenue, 2), "channel": rng.choices(["branch", "online", "agent"], [0.5, 0.4, 0.1])[0],
                         "_score": score, "high_risk_sector": int(cash_i), "foreign_ubo": 0})
    w._kyc = {r["customer_id"]: r for r in kyc_rows}
    w.eco_addr = addr_rows
    w.eco_kyc = kyc_rows


# ------------------------------------------------------------------ corporate structures and UBO
def build_ownership(w):
    rng = _rng(w, "own")
    cust_of = {a["account_id"]: a["customer_id"] for a in w.led.accounts}
    by_c = w._by_c
    pids = w.persons
    ent_rows, edge_rows, ubo_rows = [], [], []
    n_le = 0
    for b in w.businesses:
        cid = cust_of[b.account]
        roll = rng.random()
        owners = []                                           # (kind, id, share, country)

        def person(country=None):
            pool = by_c.get(country or b.country) or pids
            return rng.choice(pool)
        if roll < 0.55:
            owners = [("person", person().pid, 1.0)]
        elif roll < 0.80:
            s = rng.choice([0.5, 0.6, 0.7, 0.75, 0.8])
            owners = [("person", person().pid, s), ("person", person().pid, 1 - s)]
        else:                                                 # holding chain, 1 or 2 layers, sometimes offshore
            depth = rng.choice([1, 1, 2])
            tgt = cid
            for d in range(depth):
                n_le += 1
                le = f"LE{n_le:07d}"
                hc = b.country if rng.random() < 0.65 else rng.choice(sorted(c for c in w.js if w.js[c].hub or w.js[c].tier != "A"))
                ent_rows.append({"entity_id": le, "type": "holding_company", "country": hc, "has_account": 0})
                stake = rng.choice([1.0, 0.9, 0.8, 0.6])           # a holding rarely owns exactly 100% of the next layer; fractional stakes make the share product non-trivial
                edge_rows.append({"owner": le, "owned": tgt, "share": stake, "kind": "company"})
                tgt = le
            owners = [("person", person().pid, 0.6), ("person", person(rng.choice([b.country, hc])).pid, 0.4)]
            for kind, pid, s in owners:
                edge_rows.append({"owner": pid, "owned": tgt, "share": s, "kind": "person"})
            owners = []
        for kind, pid, s in owners:
            edge_rows.append({"owner": pid, "owned": cid, "share": round(s, 4), "kind": "person"})
    # sanctions-evasion edges from the crime layer (account-level) are kept as they are in w.ownership
    # effective ownership: product of shares along chains
    owned_by = defaultdict(list)
    for e in edge_rows:
        owned_by[e["owned"]].append(e)

    def eff(entity, mult, acc, depth=0):
        for e in owned_by.get(entity, []):
            if e["kind"] == "person":
                acc[e["owner"]] += mult * e["share"]
            elif depth < 4:
                eff(e["owner"], mult * e["share"], acc, depth + 1)
    for b in w.businesses:
        cid = cust_of[b.account]
        acc = defaultdict(float)
        eff(cid, 1.0, acc)
        ubos = {p: s for p, s in acc.items() if s > 0.25}
        if ubos:
            for p, s in sorted(ubos.items()):
                ubo_rows.append({"customer_id": cid, "person_id": p, "effective_pct": round(100 * s, 2), "basis": "ownership_gt_25pct"})
        else:
            ubo_rows.append({"customer_id": cid, "person_id": max(acc, key=acc.get) if acc else "", "effective_pct": round(100 * max(acc.values()), 2) if acc else 0.0, "basis": "senior_managing_official"})
        foreign = any(w._pid[p].country != b.country for p in acc if p in w._pid)
        w._kyc[cid]["foreign_ubo"] = int(foreign)
        w._kyc[cid]["_score"] += int(foreign)
    w.eco_entities, w.eco_edges, w.eco_ubo = ent_rows, edge_rows, ubo_rows


def finish_kyc(w):
    onb = {c["customer_id"]: c["onboarded_day"] for c in w.led.customers}
    out = []
    for r in w.eco_kyc:
        s = r.pop("_score")
        rating = "high" if s >= 3 or r["pep"] else "medium" if s >= 1 else "low"
        cdd = "EDD" if rating == "high" else "SDD" if rating == "low" and r["party_type"] == "individual" and r["expected_monthly_turnover"] < 3000 else "standard"
        cycle = {"high": 12, "medium": 24, "low": 36}[rating]
        out.append({**r, "risk_rating": rating, "cdd_level": cdd, "review_cycle_months": cycle, "onboarded_day": onb[r["customer_id"]]})
    w.eco_kyc = out


# ------------------------------------------------------------------ rails, currencies, messages, trade
def _cc_of_acct(w, acct):
    return w.acct_country[acct]


def build_payments(w):
    rng = _rng(w, "pay")
    rails, msgs = [], []
    bank_of = {a["account_id"]: w._bank_by_id[a["bank_id"]] for a in w.led.accounts}
    cust_of = {a["account_id"]: a["customer_id"] for a in w.led.accounts}
    pname = {}
    for p in w.persons:
        pname[p.account] = f"{p.first} {p.last}"
    for b in w.businesses:
        pname[b.account] = b.name
    w._pname = pname
    idx = 0
    for t in w.led.txns:
        fmt = t["payment_format"]
        s, d = t["src_account"], t["dst_account"]
        if fmt.startswith("cash"):                      # over-the-counter or ATM: no payment message, but every transaction carries a rail
            ccy = ccy_of(w.acct_country[s])
            rail = "CASH_ATM" if fmt == "cash_withdrawal" and rng.random() < 0.7 else "CASH_BRANCH"
            rails.append({"txn_id": t["txn_id"], "rail": rail, "scheme": rail, "currency": ccy, "instructed_amount": round(t["amount"] / FX_EUR[ccy], 0 if ccy in ZERO_DEC else 2),
                          "fx_eur_per_unit": FX_EUR[ccy], "charge_bearer": "", "uetr": "", "correspondent_chain": ""})
            continue
        cs, cd = w.acct_country[s], w.acct_country[d]
        eur = t["amount"]
        if fmt in ("DD", "card_purchase") and cs == cd:
            ccy = ccy_of(cs)
            if fmt == "DD":
                rail = DD_RAIL.get(cs, "SEPA_DD_CORE" if ccy == "EUR" else "DOMESTIC_ACH_DEBIT")
                scheme = rail
            else:
                rail = _pick(rng, [("CARD_VISA", .55), ("CARD_MASTERCARD", .40), ("CARD_LOCAL", .05)])
                scheme = rail
            cb = ""
        elif cs == cd:
            ccy = ccy_of(cs)
            if fmt == "wire" and (cs in RTGS or cs in {"DE", "FR", "NL", "IT", "ES", "AT", "BE", "IE", "PT", "FI"}) and eur >= 250_000:
                rail = RTGS.get(cs, "T2")
            elif cs in INSTANT:
                rail = _pick(rng, INSTANT[cs])
                lim = INSTANT_LIMITS_EUR.get(rail)
                if lim and eur > lim:
                    rail = RTGS.get(cs, "DOMESTIC_ACH")
            elif ccy == "EUR":
                rail = "SEPA_SCT_INST" if rng.random() < 0.22 and eur <= 100_000 else "SEPA_SCT"
            else:
                rail = "DOMESTIC_ACH" if fmt == "ACH" else "DOMESTIC_RTGS"
            cb = ""
            scheme = rail
        else:
            ccy = ccy_of(cs) if ccy_of(cs) in CLEARING else ("USD" if ccy_of(cs) not in ("EUR",) else "EUR")
            if ccy_of(cs) == "EUR" and ccy_of(cd) == "EUR":                  # intra-euro-area credit transfers settle through SEPA or T2, not Swift correspondents
                rail, scheme = ("T2", "T2") if (fmt == "wire" and eur >= 250_000) else ("SEPA_SCT", "SEPA_SCT")
            else:
                rail = "SWIFT_COVER" if rng.random() < 0.4 else "SWIFT_SERIAL"
                scheme = "SWIFT_CBPR+"
            cb = rng.choices(["SHAR", "DEBT", "CRED"], [0.7, 0.2, 0.1])[0]
        fx = FX_EUR[ccy]
        inst = round(eur / fx, 0 if ccy in ZERO_DEC else 2)
        row = {"txn_id": t["txn_id"], "rail": rail, "scheme": scheme, "currency": ccy, "instructed_amount": inst, "fx_eur_per_unit": fx, "charge_bearer": cb, "uetr": "", "correspondent_chain": ""}
        if rail.startswith("SWIFT") or cs != cd:         # every cross-border transaction carries a payment message (SEPA and T2 use pacs.008)
            idx += 1
            uetr = str(uuid.UUID(int=rng.getrandbits(128), version=4))
            row["uetr"] = uetr
            sb, rb = bank_of[s], bank_of[d]
            ca, cb_ = w._corr.get((sb["bic"], ccy)), w._corr.get((rb["bic"], ccy))
            if rail.startswith("SWIFT"):
                row["correspondent_chain"] = ">".join(x for x in (sb["bic"], ca, cb_ if cb_ != ca else None, rb["bic"]) if x)
            deb = {"account": s, "name": pname[s], **{k: w._addr[cust_of[s]][k2] for k, k2 in (("street", "street"), ("town", "town"), ("country", "country"))}, "agent_bic": sb["bic"]}
            cre = {"account": d, "name": pname[d], **{k: w._addr[cust_of[d]][k2] for k, k2 in (("street", "street"), ("town", "town"), ("country", "country"))}, "agent_bic": rb["bic"]}
            deb["country"], cre["country"] = w.js[cs].iso2, w.js[cd].iso2
            canon = {"msg_ref": f"FT{idx:010d}", "uetr": uetr, "value_date": _day(t["ts"]), "currency": ccy, "amount": inst, "charges": cb, "debtor": deb, "creditor": cre,
                     "remittance": "/INV/" + t["txn_id"]}
            if rail == "SWIFT_SERIAL" and ca:
                hops = [(sb["bic"], ca), (ca, cb_ if cb_ and cb_ != ca else rb["bic"])] + ([(cb_, rb["bic"])] if cb_ and cb_ != ca else [])
            else:
                hops = [(sb["bic"], rb["bic"])]
            for h, (a, b_) in enumerate(hops):
                legacy = rail.startswith("SWIFT") and not (w._bank_by_id[next(x["bank_id"] for x in w.banks if x["bic"] == a)]["mx_native"])
                if legacy:
                    body, typ, fmt_ = M.build_mt103(canon, a, b_, legacy_k=True), "MT103", "MT"
                else:
                    body, typ, fmt_ = M.build_pacs008(canon, a, b_, f"MSG{idx:09d}{h}", t["ts"]), "pacs.008", "MX"
                msgs.append({"message_id": f"M{len(msgs) + 1:09d}", "txn_id": t["txn_id"], "type": typ, "format": fmt_, "hop": h, "sender_bic": a, "receiver_bic": b_, "uetr": uetr, "body": body})
            if rail == "SWIFT_COVER" and ca:
                if sb["mx_native"]:
                    typ, fmt_, body = "pacs.009", "MX", M.build_pacs009_cov(canon, sb["bic"], ca, f"CV{idx:010d}", t["ts"])
                else:
                    typ, fmt_, body = "MT202COV", "MT", M.build_cover(canon, sb["bic"], ca, f"CV{idx:010d}")
                msgs.append({"message_id": f"M{len(msgs) + 1:09d}", "txn_id": t["txn_id"], "type": typ, "format": fmt_, "hop": 9, "sender_bic": sb["bic"], "receiver_bic": ca, "uetr": uetr, "body": body})
            # exceptions and investigations (M02/M03): status rejects, returns, recalls with answers
            if rng.random() < 0.012:
                msgs.append({"message_id": f"M{len(msgs) + 1:09d}", "txn_id": t["txn_id"], "type": "pacs.002", "format": "MX", "hop": 20, "sender_bic": rb["bic"], "receiver_bic": sb["bic"], "uetr": uetr,
                             "body": M.build_status(uetr, "RJCT", rng.choice(["AC04", "AGNT", "RC01", "BE04"]), t["ts"])})
            elif rng.random() < 0.010:
                msgs.append({"message_id": f"M{len(msgs) + 1:09d}", "txn_id": t["txn_id"], "type": "pacs.004", "format": "MX", "hop": 21, "sender_bic": rb["bic"], "receiver_bic": sb["bic"], "uetr": uetr,
                             "body": M.build_return(canon, rng.choice(["AC03", "MD07", "AM04", "NARR"]), t["ts"])})
            elif rng.random() < 0.015:
                reason = rng.choice(["DUPL", "FRAD", "TECH", "CUST"])
                msgs.append({"message_id": f"M{len(msgs) + 1:09d}", "txn_id": t["txn_id"], "type": "camt.056", "format": "MX", "hop": 22, "sender_bic": sb["bic"], "receiver_bic": rb["bic"], "uetr": uetr,
                             "body": M.build_recall(canon, reason, t["ts"])})
                msgs.append({"message_id": f"M{len(msgs) + 1:09d}", "txn_id": t["txn_id"], "type": "camt.029", "format": "MX", "hop": 23, "sender_bic": rb["bic"], "receiver_bic": sb["bic"], "uetr": uetr,
                             "body": M.build_recall_answer(uetr, rng.choice(["CNCL", "RJCR"]), t["ts"])})
        rails.append(row)
    w.eco_rails, w.eco_messages = rails, msgs


def _imo(rng, bad=False):
    d = [rng.randint(1, 9)] + [rng.randint(0, 9) for _ in range(5)]
    chk = sum(x * k for x, k in zip(d, range(7, 1, -1))) % 10
    if bad:
        chk = (chk + rng.randint(1, 9)) % 10          # fails the IMO check-digit rule
    return "IMO" + "".join(map(str, d)) + str(chk)


def build_trade(w):
    rng = _rng(w, "trade")
    biz_acct = {b.account: b for b in w.businesses}
    sch_of = {}
    for s in w.led.schemes:
        for tid in s["txn_ids"]:
            sch_of[tid] = s
    inv, docs, lcs = [], [], []
    multi_inv, pair_inv = {}, {}
    hs_keys = sorted(HS)
    for t in w.led.txns:
        if t["payment_format"] != "wire":
            continue
        sb = biz_acct.get(t["src_account"])
        s = sch_of.get(t["txn_id"])
        if not sb or sb.sector != "import_export" or t["dst_account"] not in biz_acct:
            continue
        pair = (t["src_account"], t["dst_account"])
        if not s and pair in pair_inv and rng.random() < 0.3:        # lawful instalment: a later payment settles part of an earlier invoice
            inv[pair_inv[pair]]["payment_txn_ids"] += ";" + t["txn_id"]
            continue
        hs = rng.choice(hs_keys)
        desc, base, sd = HS[hs]
        fair = base * math.exp(rng.gauss(0, sd))
        term = _pick(rng, INCOTERM_W)
        mult = 1.0
        if s and s["typology"] in ("trade_over_invoicing", "trade_under_invoicing"):
            mult = t["amount"] / s["facts"]["benchmark_unit_value"] if s.get("facts", {}).get("benchmark_unit_value") else 1.0
        if s and s["typology"] == "multiple_invoicing" and s["scheme_id"] in multi_inv:      # same invoice, further payment to another account
            inv[multi_inv[s["scheme_id"]]]["payment_txn_ids"] += ";" + t["txn_id"]
            continue
        usd = t["amount"] / FX_EUR["USD"]
        fob = usd * INCOTERM_TO_FOB[term]
        qty = fob / (fair * mult)                               # kg; price carries the multiple, quantity is the true shipment
        up = fob / qty
        method = _pick(rng, PAY_METHOD_W)
        n = len(inv) + 1
        iid = f"INV{n:08d}"
        qty_bl = qty * (1 + rng.gauss(0, 0.002)) if rng.random() > 0.03 else qty * rng.uniform(1.08, 1.25)      # 3% invoice/BL mismatches exist in lawful trade too
        inv.append({"invoice_id": iid, "txn_id": t["txn_id"], "hs6": hs, "description": desc, "quantity_kg": round(qty, 6), "unit": "KG", "unit_price_usd_per_kg": round(up, 6),
                    "incoterm": term, "currency": "USD", "invoice_value_usd": round(fob, 2), "payment_method": method, "exporter_account": t["dst_account"], "importer_account": t["src_account"], "payment_txn_ids": t["txn_id"]})
        if s and s["typology"] == "multiple_invoicing":
            multi_inv[s["scheme_id"]] = len(inv) - 1
        if not s:
            pair_inv[pair] = len(inv) - 1
        phantom = bool(s and s["typology"] == "phantom_shipment")
        docs.append({"invoice_id": iid, "bl_number": "" if (phantom and rng.random() < 0.7) or (not phantom and rng.random() < 0.02) else f"BL{n:09d}",
                     "vessel_imo": _imo(rng, bad=(phantom and rng.random() < 0.85) or rng.random() < 0.01), "port_loading": f"{w.acct_country[t['dst_account']]}{rng.choice(_L)}{rng.choice(_L)}{rng.choice(_L)}",
                     "port_discharge": f"{w.acct_country[t['src_account']]}{rng.choice(_L)}{rng.choice(_L)}{rng.choice(_L)}", "gross_weight_kg": round(qty_bl * 1.03, 1),
                     "containers": max(1, int(qty_bl / 20000) + 1), "insured_pct": 110 if term in ("CIF", "CIP") else "", "country_of_origin": w.acct_country[t["dst_account"]]})
        if method == "documentary_credit":
            lcs.append({"invoice_id": iid, "mt700": f":27:1/1\n:40A:IRREVOCABLE\n:20:LC{n:09d}\n:31C:{_day(t['ts']).replace('-', '')[2:]}\n:32B:USD{fob:.2f}".replace(".", ",", 1)
                        + f"\n:43P:ALLOWED\n:44F:{docs[-1]['port_loading']}\n:44E:{docs[-1]['port_discharge']}\n:45A:{desc} HS{hs} INCOTERMS 2020 {term}\n:46A:COMMERCIAL INVOICE, PACKING LIST, FULL SET B/L\n:48:21 DAYS\n:49:WITHOUT",
                        "discrepancy": int(rng.random() < 0.08)})
    w.eco_invoices, w.eco_trade_docs, w.eco_lcs = inv, docs, lcs


def build_ecosystem(w):
    build_banks(w)
    build_kyc(w)
    build_ownership(w)
    finish_kyc(w)
    build_payments(w)
    build_cards_mandates(w)
    build_trade(w)
    from .statements import build_statements
    build_statements(w)
    return w


def build_cards_mandates(w):
    """Card register (issuer BIN, network) and direct-debit mandates (creditor identifier, scheme). Derived from the ledger's DD and card flows."""
    rng = _rng(w, "cards")
    rail_of = {r["txn_id"]: r["rail"] for r in w.eco_rails}
    cust_of = {a["account_id"]: a["customer_id"] for a in w.led.accounts}
    bank_of = {a["account_id"]: w._bank_by_id[a["bank_id"]] for a in w.led.accounts}
    net_by_acct = {}
    for t in w.led.txns:
        if t["payment_format"] == "card_purchase":
            net_by_acct.setdefault(t["src_account"], Counter())[rail_of[t["txn_id"]]] += 1
    cards = []
    for p in w.persons:
        if not p.card:
            continue
        net = net_by_acct[p.account].most_common(1)[0][0] if p.account in net_by_acct else "CARD_VISA"
        cards.append({"card_id": p.card, "customer_id": cust_of[p.account], "account_id": p.account, "network": net, "issuer_bic": bank_of[p.account]["bic"],
                      "bin": f"{(4 if net == 'CARD_VISA' else 5):d}{rng.randrange(10**5):05d}", "expiry": f"{rng.randint(2027, 2031)}-{rng.randint(1, 12):02d}"})
    first_dd = {}
    for t in w.led.txns:
        if t["payment_format"] == "DD":
            first_dd.setdefault((t["src_account"], t["dst_account"]), t["txn_id"])
    mand = []
    for m in w.mandates:
        tid = first_dd.get((m["debtor_account"], m["creditor_account"]))
        mand.append({**m, "scheme": rail_of[tid] if tid else "", "creditor_id": f"CI{zlib.crc32(m['creditor_account'].encode()) % 10**8:08d}", "sequence": "RCUR", "active": 1 if tid else 0})
    w.eco_cards, w.eco_mandates = cards, mand


def checks(w) -> dict:
    """Integrity checks of the ecosystem layer (all must be 0 violations for the release gate)."""
    v = Counter()
    for b in w.eco_banks:
        if not M.BIC_RE.match(b["bic"]) or b["bic"][7] != "0":      # second location char 0 = Swift test BIC
            v["bad_bic"] += 1
    for m in w.eco_messages:
        if m["type"] == "MT103":
            c = M.parse_mt103(m["body"])
            if [d for d in M.validate_canonical(c) if "town_or_country" not in d]:   # legacy 50K/59 is unstructured by design (P01 defect class)
                v["mt103_invalid"] += 1
        elif m["type"] in ("pacs.002", "pacs.004", "pacs.009", "camt.056", "camt.029"):
            try:
                if M.message_uetr(m["body"]) != m["uetr"]:
                    v["exception_uetr_mismatch"] += 1
            except Exception:
                v["exception_malformed"] += 1
        elif m["type"] == "pacs.008":
            c = M.parse_pacs008(m["body"])
            if M.validate_canonical(c):
                v["pacs008_invalid"] += 1
    cust = {c["customer_id"] for c in w.led.customers}
    for r in w.eco_kyc:
        if r["customer_id"] not in cust:
            v["kyc_orphan"] += 1
    held = defaultdict(float)
    for e in w.eco_edges:
        held[e["owned"]] += e["share"] if e["kind"] == "person" else 0.0
    for k, sh in held.items():
        if sh > 1.0 + 1e-6:
            v["ownership_gt_100pct"] += 1
    for e in w.eco_ubo:
        if e["basis"] == "ownership_gt_25pct" and e["effective_pct"] <= 25:
            v["ubo_threshold"] += 1
    tids = {t["txn_id"] for t in w.led.txns}
    rails_by_tx = {r["txn_id"]: r for r in w.eco_rails}
    msg_tx = {m["txn_id"] for m in w.eco_messages}
    for t in w.led.txns:
        if t["txn_id"] not in rails_by_tx:
            v["txn_without_rail"] += 1
        if w.acct_country[t["src_account"]] != w.acct_country[t["dst_account"]] and t["txn_id"] not in msg_tx:
            v["cross_border_without_message"] += 1
    for r in w.eco_rails:
        if r["txn_id"] not in tids or r["instructed_amount"] <= 0:
            v["rail_row"] += 1
    dd_pairs = {(m["debtor_account"], m["creditor_account"]) for m in w.eco_mandates if m["active"]}
    for t in w.led.txns:
        if t["payment_format"] == "DD" and (t["src_account"], t["dst_account"]) not in dd_pairs:
            v["dd_without_mandate"] += 1
    for c in w.eco_cards:
        if c["network"] not in ("CARD_VISA", "CARD_MASTERCARD", "CARD_LOCAL"):
            v["card_network"] += 1
    from .statements import check_statements
    for k, n in check_statements(w).items():
        v[k] += n
    for r in w.eco_returns:
        if r["amount"] <= 0 or r["reason_code"] != "AM04":
            v["dd_return_row"] += 1
    acct_c = w.acct_country
    for t in w.led.txns:
        r = rails_by_tx.get(t["txn_id"])
        if not r:
            continue
        if r["rail"] in ("RTP", "FEDNOW", "FPS", "UPI") and t["amount"] > INSTANT_LIMITS_EUR[r["rail"]] + 1:
            v["instant_rail_over_limit"] += 1
        if r["rail"] in ("SEPA_SCT", "SEPA_SCT_INST") and not (ccy_of(acct_c[t["src_account"]]) == "EUR" and ccy_of(acct_c[t["dst_account"]]) == "EUR"):
            v["sepa_outside_euro_area"] += 1
        if r["rail"].startswith("SWIFT") and acct_c[t["src_account"]] == acct_c[t["dst_account"]]:
            v["swift_domestic"] += 1
        if r["rail"].startswith("CARD_") != (t["payment_format"] == "card_purchase"):
            v["card_rail_mismatch"] += 1
    for i in w.eco_invoices:
        if abs(i["quantity_kg"] * i["unit_price_usd_per_kg"] - i["invoice_value_usd"]) > 0.01 * i["invoice_value_usd"] + 1:
            v["invoice_arithmetic"] += 1
    return {"violations": dict(v), "total_violations": sum(v.values()), "trade_price_rule": trade_price_rule(w),
            "counts": {"banks": len(w.eco_banks), "correspondent_relationships": len(w.eco_corr), "addresses": len(w.eco_addr), "kyc": len(w.eco_kyc),
                       "legal_entities": len(w.eco_entities), "ownership_edges": len(w.eco_edges), "ubo_rows": len(w.eco_ubo), "rail_rows": len(w.eco_rails), "cards": len(w.eco_cards), "statements": len(w.eco_statements), "balances": w.eco_balances, "label_audit": label_audit(w), "dd_mandates": len(w.eco_mandates),
                       "messages": len(w.eco_messages), "invoices": len(w.eco_invoices), "letters_of_credit": len(w.eco_lcs)},
            "rails": dict(Counter(r["rail"] for r in w.eco_rails).most_common()), "risk_ratings": dict(Counter(r["risk_rating"] for r in w.eco_kyc))}


def _imo_ok(imo: str) -> bool:
    n = imo[3:]
    return len(n) == 7 and n.isdigit() and sum(int(x) * k for x, k in zip(n[:6], range(7, 1, -1))) % 10 == int(n[6])


def _wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    den = 1 + z * z / n
    c = p + z * z / (2 * n)
    r = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return ((c - r) / den, (c + r) / den)


def label_audit(w) -> dict:
    """Where an ecosystem attribute still differs by crime label (a possible proxy). Reported, not hidden: shared registered address is a deliberate red flag
    and shells only exist through crime, so the address rate differs by label by construction; invoices are produced for every import/export wire."""
    in_crime = {a for s in w.led.schemes if s["kind"] == "laundering" for a in s["accounts"]}
    cust_of = {a["account_id"]: a["customer_id"] for a in w.led.accounts}
    sh = defaultdict(lambda: [0, 0])
    for b in w.businesses:
        k = "crime_account" if b.account in in_crime else "other"
        sh[k][0] += w._addr[cust_of[b.account]]["shared_registered_address"]
        sh[k][1] += 1
    inv_tx = {i["txn_id"] for i in w.eco_invoices}
    biz = {b.account for b in w.businesses if b.sector == "import_export"}
    cov = defaultdict(lambda: [0, 0])
    for t in w.led.txns:
        if t["payment_format"] == "wire" and t["src_account"] in biz and t["dst_account"] in {b.account for b in w.businesses}:
            k = "crime_txn" if t["label"] == 1 else "other"
            cov[k][0] += t["txn_id"] in inv_tx
            cov[k][1] += 1
    return {"shared_address_rate": {k: round(a / n, 3) if n else None for k, (a, n) in sh.items()}, "invoice_coverage_import_export_wires": {k: round(a / n, 3) if n else None for k, (a, n) in cov.items()}}


def trade_price_rule(w) -> dict:
    """KB P07/M07 rules, estimated from the invoices themselves (no generator parameters):
    price rule = robust z of log unit value per HS6 (median, 1.4826 MAD), |z| > 3; document rule = missing B/L or invalid IMO check digit;
    duplicate rule = one invoice paid more than once. Recall per typology, false alerts on all other invoices."""
    import statistics
    by = defaultdict(list)
    for i in w.eco_invoices:
        by[i["hs6"]].append(math.log(i["unit_price_usd_per_kg"]))
    ref = {}
    for h, v in by.items():
        if len(v) >= 10:
            med = statistics.median(v)
            ref[h] = (med, max(0.05, 1.4826 * statistics.median(abs(x - med) for x in v)))
    docs = {d["invoice_id"]: d for d in w.eco_trade_docs}
    typ_of = {}
    for s in w.led.schemes:
        for t in s["txn_ids"]:
            typ_of[t] = s["typology"]
    out, fp, tn = {}, 0, 0
    hits = defaultdict(lambda: [0, 0])
    for i in w.eco_invoices:
        d = docs[i["invoice_id"]]
        z = (math.log(i["unit_price_usd_per_kg"]) - ref[i["hs6"]][0]) / ref[i["hs6"]][1] if i["hs6"] in ref else 0.0
        flags = {"price": abs(z) > 3, "documents": (not d["bl_number"]) or not _imo_ok(d["vessel_imo"]), "duplicate": ";" in i["payment_txn_ids"]}
        typ = typ_of.get(i["txn_id"], "")
        want = {"trade_over_invoicing": "price", "trade_under_invoicing": "price", "phantom_shipment": "documents", "multiple_invoicing": "duplicate"}.get(typ)
        if want:
            hits[typ][0] += flags[want]
            hits[typ][1] += 1
        else:
            fp += any(flags.values())
            tn += not any(flags.values())
    for typ, (h, n) in sorted(hits.items()):
        out[f"{typ}_recall"] = round(h / n, 3)
        out[f"{typ}_n"] = n
        out[f"{typ}_recall_wilson95"] = [round(x, 3) for x in _wilson(h, n)]
    out["false_alert_rate_other_invoices"] = round(fp / (fp + tn), 4) if fp + tn else None
    out["other_n"] = fp + tn
    return out
