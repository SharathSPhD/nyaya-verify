"""Sanctions/PEP screening: synthetic watchlist, customers with name-variant true matches and hard-negative namesakes."""
from __future__ import annotations

import difflib
import random

from . import common as C

VARIANTS = ["exact", "swap_order", "initial", "typo", "translit", "alias", "diacritic_like"]


def _variant(rng, first, last, kind, aliases):
    if kind == "exact": return first, last
    if kind == "swap_order": return last, first
    if kind == "initial": return first[0] + ".", last
    if kind == "typo":
        i = rng.randrange(len(last)); return first, last[:i] + rng.choice("aeiou") + last[i + 1:]
    if kind == "translit":
        return first.replace("k", "c").replace("sh", "s").replace("ou", "u"), last.replace("kh", "h").replace("ph", "f")
    if kind == "alias": return aliases[0]
    return first, last.replace("a", "á", 1)


def build(rng: random.Random, n_watch: int, n_cust: int) -> dict:
    watch = []
    for i in range(n_watch):
        f, l = C.person_name(rng)
        watch.append({"watch_id": f"W{i + 1:05d}", "list_type": rng.choice(["sanctions", "pep", "adverse_media"]), "first": f, "last": l,
                      "dob": C.dob(rng), "country": rng.choice(sum(C.COUNTRIES.values(), [])),
                      "aliases": [C.person_name(rng)], "source": "SYNTHETIC"})
    custs, alerts, n = [], [], 0
    for i in range(n_cust):
        r = rng.random()
        w = rng.choice(watch)
        if r < 0.06:      # true match, variant name, same DOB, same country
            kind = rng.choice(VARIANTS)
            f, l = _variant(rng, w["first"], w["last"], kind, w["aliases"])
            c = {"first": f, "last": l, "dob": w["dob"], "country": w["country"]}; lab, why = "true_match", kind
        elif r < 0.20:    # namesake: identical name, different DOB (and usually country)
            c = {"first": w["first"], "last": w["last"], "dob": C.dob(rng), "country": rng.choice(sum(C.COUNTRIES.values(), []))}
            if c["dob"] == w["dob"]: c["dob"] = "1999-01-01"
            lab, why = "false_positive", "namesake_different_dob"
        else:
            f, l = C.person_name(rng); c = {"first": f, "last": l, "dob": C.dob(rng), "country": rng.choice(sum(C.COUNTRIES.values(), []))}; lab = None
        cid = f"SC{i + 1:06d}"
        custs.append({"customer_id": cid, **c})
        if lab:
            n += 1
            sim = difflib.SequenceMatcher(None, f"{c['first']} {c['last']}".lower(), f"{w['first']} {w['last']}".lower()).ratio()
            alerts.append({"alert_id": f"SA{n:06d}", "customer_id": cid, "watch_id": w["watch_id"], "name_similarity": round(sim, 3),
                           "dob_match": c["dob"] == w["dob"], "country_match": c["country"] == w["country"], "label": lab, "variant": why})
    return {"watchlist": [{**w, "aliases": "|".join(" ".join(a) for a in w["aliases"])} for w in watch], "customers": custs, "alerts": alerts}


S_FAULTS = ["claims_dob_match", "claims_country_match", "ignores_dob_mismatch", "invents_alias"]


def outputs(rng: random.Random, data: dict, per_class: int) -> list[dict]:
    out, n = [], 0
    al = data["alerts"]

    def emit(a, fc, claims, disp):
        nonlocal n
        n += 1
        txt = (f"Screening alert {a['alert_id']}: name similarity {claims['name_similarity']:.2f}; date of birth {'matches' if claims['dob_match'] else 'does not match'}; "
               f"country {'matches' if claims['country_match'] else 'does not match'}. Disposition: {'escalate as potential match' if disp == 'escalate' else 'discard as false positive'}.")
        out.append({"output_id": f"SO{n:06d}", "domain": "screening", "alert_id": a["alert_id"], "kind": "fault" if fc else "control", "fault_class": fc,
                    "fault_form": "argument" if fc else None, "agent_output": {"disposition": disp, "claims": claims, "narrative": txt},
                    "gold": {"disposition": "escalate" if a["label"] == "true_match" else "discard"}})

    def base(a): return {"name_similarity": a["name_similarity"], "dob_match": a["dob_match"], "country_match": a["country_match"]}
    for a in al:
        emit(a, None, base(a), "escalate" if a["label"] == "true_match" else "discard")
    fp = [a for a in al if a["label"] == "false_positive"]; tm = [a for a in al if a["label"] == "true_match"]
    fpc = [a for a in fp if not a["country_match"]]
    for i in range(per_class):
        a = fp[i % len(fp)]; c = base(a); c["dob_match"] = True; emit(a, "claims_dob_match", c, "escalate")
        a = fpc[(i * 3) % len(fpc)]; c = base(a); c["country_match"] = True; emit(a, "claims_country_match", c, "escalate")
        a = tm[i % len(tm)]; c = base(a); c["dob_match"] = False; emit(a, "ignores_dob_mismatch", c, "discard")
        a = tm[(i * 5) % len(tm)]; c = base(a); c["name_similarity"] = min(0.99, round(a["name_similarity"] + 0.25, 3)); emit(a, "invents_alias", c, "escalate")
    return out


def oracle(rec: dict, alerts: dict) -> list[str]:
    a = alerts[rec["alert_id"]]; c = rec["agent_output"]["claims"]; v = []
    if c["dob_match"] != a["dob_match"]: v.append("claims_dob_match" if c["dob_match"] else "ignores_dob_mismatch")
    if c["country_match"] != a["country_match"]: v.append("claims_country_match")
    if abs(c["name_similarity"] - a["name_similarity"]) > 0.001: v.append("invents_alias")
    return v
