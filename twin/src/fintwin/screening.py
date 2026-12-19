"""Sanctions-screening world: a public-domain watchlist (OFAC SDN names, DOBs synthetic), customers from the
twin's population, planted true matches (name variants) and namesakes (false positives), alerts from a matcher."""
from __future__ import annotations

import difflib
import random

from . import names
from .model import EPOCH
from .sources import load_snapshots
from .world import World

VARIANTS = ["exact", "transliteration", "typo", "reordered", "alias"]
_TRANSLIT = [("ou", "u"), ("kh", "h"), ("sh", "s"), ("ph", "f"), ("w", "v"), ("y", "i"), ("ee", "i"), ("oo", "u")]


def _dob(rng) -> str:
    from datetime import timedelta
    return (EPOCH - timedelta(days=rng.randint(22 * 365, 80 * 365))).strftime("%Y-%m-%d")


def _parse(name: str) -> tuple[str, str]:
    name = name.strip()
    if "," in name:
        last, first = name.split(",", 1)
        return first.strip().title(), last.strip().title()
    toks = name.split()
    return (" ".join(toks[:-1]).title(), toks[-1].title()) if len(toks) > 1 else ("", name.title())


def _variant(rng, first, last, kind, alias):
    if kind == "alias" and alias:
        return alias
    if kind == "reordered":
        return last, first
    if kind == "transliteration":
        for a, b in rng.sample(_TRANSLIT, len(_TRANSLIT)):
            if a in first.lower() or a in last.lower():
                return first.lower().replace(a, b).title(), last.lower().replace(a, b).title()
        return first, (last[:-1] + rng.choice("aeiou")) if len(last) > 3 else last
    if kind == "typo":
        s = last if len(last) > 4 else first
        if len(s) < 4:
            return first, last
        i = rng.randrange(1, len(s) - 1)
        t = s[:i] + s[i + 1:] if rng.random() < 0.5 else s[:i] + s[i] + s[i:]
        return (first, t) if s is last else (t, last)
    return first, last


def build_watchlist(w: World, rng: random.Random) -> list[dict]:
    """Fully synthetic list whose country, entry-type and programme mix follows OFAC SDN aggregates."""
    wb, ofac = load_snapshots()
    iso3to2 = {k: c["iso2"] for k, c in wb["countries"].items()}
    ent = {iso3to2[k]: v for k, v in ofac["entries_by_country"].items() if k in iso3to2}
    countries = sorted(ent)
    weights = [ent[c] for c in countries]
    bt = ofac["by_type"]
    p_ind = bt.get("individual", 1) / max(1, bt.get("individual", 1) + bt.get("entity", 1))
    out = []
    for i in range(w.cfg.n_watch):
        c = rng.choices(countries, weights)[0]
        region = w.js[c].region if c in w.js else "Europe & Central Asia"
        indiv = rng.random() < p_ind
        if indiv:
            f, l = names.person_name(rng, region, 0.12)
            al = [_variant(rng, f, l, rng.choice(["transliteration", "typo"]), None)]
            dob = _dob(rng)
        else:
            f, l, al, dob = "", names.company_name(rng, region), [], ""
        out.append({"watch_id": f"W{i + 1:05d}", "list_type": "sanctions", "first": f, "last": l, "dob": dob, "country": c,
                    "aliases": al, "source": "SYNTHETIC (country/type/programme mix follows OFAC SDN aggregates)",
                    "type": "individual" if indiv else "entity", "program": ofac["top_program_by_country"].get(
                        next((k for k, v in iso3to2.items() if v == c), ""), "")})
    n_pep = max(5, len(out) // 7)
    codes = [k for k, j in w.js.items() if j.banks]
    for j in range(n_pep):                                    # fully synthetic PEP / adverse-media entries
        c = rng.choice(codes)
        f, l = names.person_name(rng, w.js[c].region, 0.0)
        out.append({"watch_id": f"W{len(out) + 1:05d}", "list_type": rng.choice(["pep", "adverse_media"]), "first": f,
                    "last": l, "dob": _dob(rng),
                    "country": c, "aliases": [], "source": "SYNTHETIC", "type": "individual", "program": ""})
    return out


def build_screening(w: World) -> dict:
    rng = random.Random(f"{w.cfg.seed}:screen")
    watch = w.watch
    inds = [x for x in watch if x["type"] == "individual" and x["first"]]
    n_cust = min(3000, len(w.persons))
    base = rng.sample(w.persons, n_cust)
    custs, alerts = [], []
    for i, p in enumerate(base):
        custs.append({"customer_id": f"SC{i + 1:06d}", "first": p.first, "last": p.last, "dob": p.dob, "country": p.country})
    n = len(custs)
    n_true = max(10, round(0.06 * n_cust))
    n_same = max(20, round(0.12 * n_cust))
    n = 0

    def alert(cid, c, wt, label, why):
        nonlocal n
        n += 1
        sim = difflib.SequenceMatcher(None, f"{c['first']} {c['last']}".lower(), f"{wt['first']} {wt['last']}".lower()).ratio()
        alerts.append({"alert_id": f"SA{n:06d}", "customer_id": cid, "watch_id": wt["watch_id"], "name_similarity": round(sim, 3),
                       "dob_match": c["dob"] == wt["dob"], "country_match": c["country"] == wt["country"], "label": label, "variant": why})

    for k in range(n_true):
        wt = rng.choice(inds)
        kind = VARIANTS[k % len(VARIANTS)]
        f, l = _variant(rng, wt["first"], wt["last"], kind, wt["aliases"][0] if wt["aliases"] else None)
        c = {"first": f, "last": l, "dob": wt["dob"], "country": wt["country"] or rng.choice(list(w.js))}
        cid = f"SC{len(custs) + 1:06d}"
        custs.append({"customer_id": cid, **c})
        alert(cid, c, wt, "true_match", kind)
    for k in range(n_same):
        wt = rng.choice(inds)
        how = ("namesake_different_dob", "namesake_different_country", "common_name_collision")[k % 3]
        dob = wt["dob"]
        while dob == wt["dob"]:
            dob = _dob(rng)
        same_c = wt["country"] if wt["country"] in w.js else rng.choice(list(w.js))
        other = rng.choice([k2 for k2 in w.js if k2 != wt["country"]])
        c = {"first": wt["first"], "last": wt["last"], "dob": dob,
             "country": same_c if how == "namesake_different_dob" else other}
        cid = f"SC{len(custs) + 1:06d}"
        custs.append({"customer_id": cid, **c})
        alert(cid, c, wt, "false_positive", how)
    # organic alerts: matcher over the base population (common-name collisions with the list)
    by_last: dict[str, list] = {}
    for x in inds:
        by_last.setdefault(x["last"].lower(), []).append(x)
    for c, cust in zip(base, custs):
        for wt in by_last.get(c.last.lower(), []):
            sim = difflib.SequenceMatcher(None, f"{c.first} {c.last}".lower(), f"{wt['first']} {wt['last']}".lower()).ratio()
            if sim >= 0.8 and c.dob != wt["dob"]:
                alert(cust["customer_id"], cust, wt, "false_positive", "common_name_collision")
    watchlist = [{"watch_id": x["watch_id"], "list_type": x["list_type"], "first": x["first"], "last": x["last"], "dob": x["dob"],
                  "country": x["country"], "aliases": "|".join(" ".join(a) for a in x["aliases"]), "source": x["source"]} for x in watch]
    return {"watchlist": watchlist, "customers": custs, "alerts": alerts}
