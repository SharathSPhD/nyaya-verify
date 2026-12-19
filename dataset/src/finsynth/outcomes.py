"""Outcome history per policy, with planted upadhi (hidden conditions under which a stated rule fails).
Reference semantics (dataset-defined, documented): a rule applies on a date if inside its effective window and all
conditions hold; the highest-priority applicable rule decides; equal-priority conflict -> ESCALATE; none -> NO_RULE.
Half of the templates get a planted upadhi, half are clean controls."""
from __future__ import annotations

import json
import random
from datetime import date, timedelta
from pathlib import Path

D0, D1 = date(2025, 1, 1), date(2026, 5, 31)


def _rand_val(rng, a):
    t = a["type"]
    if t == "bool": return rng.random() < 0.4
    if t == "enum": return rng.choice(a["values"])
    lo, hi = a.get("min"), a.get("max")
    lo = 0.0 if lo is None else lo; hi = (lo + 100.0) if hi is None else hi
    v = rng.uniform(lo, hi)
    return int(v) if t == "int" else round(v, 2)


def _sat(rng, a, c):
    op, v = c["op"], c["value"]
    if op == "eq": return v
    if op == "in": return rng.choice(v)
    if op == "ne":
        if a["type"] == "bool": return not v
        if a["type"] == "enum": return rng.choice([x for x in a["values"] if x != v] or [v])
        return v + 1
    step = 1 if a["type"] == "int" else 0.01
    return {"ge": v, "gt": v + step, "le": v, "lt": v - step}[op]


def _holds(c, x):
    if x is None: return False
    op, v = c["op"], c["value"]
    try:
        if op == "eq": return x == v
        if op == "ne": return x != v
        if op == "in": return x in v
        if op == "ge": return x >= v
        if op == "gt": return x > v
        if op == "le": return x <= v
        return x < v
    except TypeError:
        return False


def decide(rules, case, d: str):
    app = [r for r in rules if r["effective_from"] <= d and (not r["effective_to"] or d <= r["effective_to"]) and all(_holds(c, case.get(c["attr"])) for c in r["conditions"])]
    if not app: return "NO_RULE", None
    top = max(r["priority"] for r in app)
    best = [r for r in app if r["priority"] == top]
    if len({r["conclusion"] for r in best}) > 1: return "ESCALATE", None
    return best[0]["conclusion"], best[0]["id"]


def _gen(t, n, rng, plant):
    attrs = {a["name"]: a for a in t["attributes"]}
    vals = t["predicate"]["values"]
    rules = t["rules"]
    target = next(r for r in rules if r["id"] == plant["rule_id"] and not r["effective_to"]) if plant else None
    rows = []
    for i in range(n):
        case = {k: _rand_val(rng, a) for k, a in attrs.items()}
        if target and rng.random() < 0.5:     # make the target rule fire often enough to be learnable
            for c in target["conditions"]: case[c["attr"]] = _sat(rng, attrs[c["attr"]], c)
        d = (D0 + timedelta(days=rng.randrange((D1 - D0).days))).isoformat()
        if target: d = max(d, target["effective_from"])
        pol, rid = decide(rules, case, d)
        actual = pol
        if plant and rid == plant["rule_id"] and case[plant["hidden_attr"]] == plant["trigger_value"]:
            actual = plant["flipped_conclusion"]
        elif rng.random() < 0.02 and pol in vals:        # label noise
            actual = [v for v in vals if v != pol][0]
        rows.append({"case_id": f"{t['name'][:4]}-{i:04d}", "date": d, "attributes": case, "policy_outcome": pol, "deciding_rule": rid, "actual_outcome": actual})
    return rows


def build_one(t: dict, n: int, seed: str) -> tuple[list[dict], dict | None]:
    """Half of templates try to plant an upadhi; a plant is kept only if >= 10 outcomes actually deviate (learnable)."""
    rng = random.Random(seed)
    vals = t["predicate"]["values"]
    if rng.random() < 0.5 and len(vals) == 2:
        vy = [r for r in t["rules"] if r["kind"] == "vyapti" and not r["effective_to"] and r["conclusion"] in vals]
        rng.shuffle(vy)
        for r in vy[:6]:
            used = {c["attr"] for c in r["conditions"]}
            cand = [a for a in t["attributes"] if a["name"] not in used and a["type"] in ("bool", "enum")]
            if not cand: continue
            a = rng.choice(cand)
            plant = {"rule_id": r["id"], "hidden_attr": a["name"], "trigger_value": True if a["type"] == "bool" else rng.choice(a["values"]),
                     "flipped_conclusion": [v for v in vals if v != r["conclusion"]][0], "note": "rule fails when hidden attr equals trigger; not stated in the policy"}
            rows = _gen(t, n, rng, plant)
            if sum(1 for x in rows if x["actual_outcome"] != x["policy_outcome"]) >= 10:
                return rows, plant
    return _gen(t, n, rng, None), None


def find_upadhi(rows: list[dict], rule_id: str, min_n: int = 8) -> tuple[str, object] | None:
    """Reference finder: attribute=value (bool/enum) explaining >=90% of disagreements with >=90% precision, among cases the rule decided."""
    dec = [r for r in rows if r["deciding_rule"] == rule_id]
    bad = [r for r in dec if r["actual_outcome"] != r["policy_outcome"]]
    if len(bad) < min_n: return None
    best = None
    for k in dec[0]["attributes"]:
        for v in {json.dumps(r["attributes"][k]) for r in dec if not isinstance(r["attributes"][k], float)}:
            val = json.loads(v)
            hit = [r for r in dec if r["attributes"][k] == val]
            tp = sum(1 for r in hit if r in bad)
            if hit and tp / len(hit) >= 0.9 and tp / len(bad) >= 0.9 and (best is None or tp > best[2]): best = (k, val, tp)
    return (best[0], best[1]) if best else None


def build(templates_dir: Path, out: Path, splits=("dev",), n: int = 200) -> dict:
    (out / "outcomes").mkdir(parents=True, exist_ok=True)
    index, found, planted = [], 0, 0
    for split in splits:
        for f in sorted((templates_dir / split).glob("*.json")):
            t = json.loads(f.read_text())
            rows, plant = build_one(t, n, f"{split}:{t['name']}")
            (out / "outcomes" / f"{t['name']}.jsonl").write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows))
            rec = {"template": t["name"], "split": split, "n": n, "planted_upadhi": plant}
            if plant:
                planted += 1
                g = find_upadhi(rows, plant["rule_id"])
                rec["reference_finder_recovers"] = bool(g and g == (plant["hidden_attr"], plant["trigger_value"]))
                found += rec["reference_finder_recovers"]
            index.append(rec)
    (out / "outcomes" / "index.jsonl").write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in index))
    return {"templates": len(index), "planted": planted, "reference_finder_recovered": found}
