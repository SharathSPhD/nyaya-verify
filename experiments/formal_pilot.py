"""Pilot: can Claude write the AnTT statement (the data) for a case, or does autoformalization drift?

The checker (Nyaya.antt) and the theorems are fixed. Claude only serialises case and argument into the
two terms `C` and `A`. We then ask the kernel the same questions as for the deterministic encoder.
  gen   (needs `claude -p`, run where it is signed in):  python experiments/formal_pilot.py gen
  score (needs ANTT_BIN/ANTT_LIB):                       python experiments/formal_pilot.py score
Budget: one `claude -p` call per template (4 calls, 10 items each), through experiments/cli_budget.py.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from certify import build, load  # noqa: E402
from nyaya_verify.formal import AnttArm, load_config  # noqa: E402
from nyaya_verify.formal.encode import ts  # noqa: E402

ROOT = Path(__file__).parents[1]
OUT = ROOT / "results" / "formal"
TIMEKEYS = {"observed_at", "valid_from", "valid_to", "decision_time", "effective_from", "effective_to",
            "window_from", "window_to"}
PRELUDE = (ROOT / "src/nyaya_verify/formal/antt/Nyaya.antt").read_text()

SYSTEM = f"""You translate a compliance case and an analyst's argument into two AnTT (a dependent type theory, Agda-like syntax) terms, C : Cs and A : Ag, for a fixed checker. You write data only; never change the checker.
Constructors (all arguments are natural numbers or the shown types; Lst is a list built with nil / cons x xs):
{PRELUDE[PRELUDE.index('pub data Lst'):PRELUDE.index('abbrev pub ite')]}
Encoding rules (per item, ids are independent between items):
- Numbers, ids: every string (entity, attribute, limiter, rule id, predicate, outcome value, decision, search id, source name, evidence id) becomes a distinct positive integer you choose, consistently within the item. Evidence ids must be numbered in alphabetical order of the original ids (smaller number = alphabetically first), because ties break by id.
- Values: a number x is `NUM + k` with k = round(x * 1000000000); a boolean is `BOOL + 0` (false) or `BOOL + 1` (true); a string value is `STR + j` where j is the integer you gave that string. NUM, STR, BOOL, INF are constants in scope. Times are already given as epoch seconds. A missing valid_from is 0; a missing valid_to or effective_to is INF.
- Ev rank = index of the evidence's pramana in pack.pramana_precedence (not in the list = its length). Rl kind: vyapti = 0, indicator = 1. Cnd op codes: eq 0, ne 1, gt 2, ge 3, lt 4, le 5; an `in` condition is mk_cin attr (list of values). Rq: pratiyogin attribute, min variants, window_days * 86400, required sources. Sr: id, pratiyogin attribute, window_from, window_to, variants_checked, sources.
- mk_cs decision_time entities evidence rules requirements searches esc ex tt scopes, where esc = id of pack.escalate_decision, ex = id of pack.decisions[thesis predicate][thesis value] (0 if there is none), tt = BOOL + 1, scopes = one mk_sc attribute limiter value for each pack.attr_scopes entry.
- mk_ag subject predicate value decision hetus cited_rules absences rebuttals. Hetu = mk_ht n subject attribute value evidence_ids (n = 1, 2, ...). Cited rule = mk_fa rule_id version. Absence claim = mk_ab pratiyogin_attribute subject search_id (0 if none). Rebuttal = mk_rb rule_id ground, ground: none 0, lower_priority 1, conditions_unmet 2, not_in_force 3.
- Each term must be one single-line AnTT expression, fully parenthesised, using only the names above, +, and numerals.
Answer with one JSON object and nothing else: {{"<item id>": {{"C": "<term>", "A": "<term>"}}, ...}}."""


def walk(x):
    if isinstance(x, dict):
        return {k: (ts(datetime.fromisoformat(v)) if k in TIMEKEYS and isinstance(v, str) else walk(v)) for k, v in x.items()}
    if isinstance(x, list):
        return [walk(v) for v in x]
    return x


def payload(it):
    return {"id": it.id, "case": walk(it.case.model_dump(mode="json")), "argument": it.argument.model_dump(mode="json")}


def pack_payload(pack):
    pk = pack.model_dump(mode="json")
    return walk({k: pk[k] for k in ("decisions", "pramana_precedence", "absence_requirements", "rules",
                                    "escalate_decision", "attr_scopes")})


def select(per_faults=6, per_clean=4, seed=101, templates=4):
    """40 items: for each of 4 dev templates, 6 faults of distinct classes and 4 clean items."""
    out = []
    for n, s in enumerate(load(ROOT / "templates" / "dev")[:templates]):
        pack, items, _ = build(s, 1, 2, seed)
        faults = {}
        for it in items:
            if it.kind == "fault":
                faults.setdefault(it.hetvabhasa, it)
        names = sorted(faults)
        rot = names[2 * n % len(names):] + names[:2 * n % len(names)]
        picked = [faults[c] for c in rot[:per_faults]]
        clean = [it for it in items if it.kind != "fault"][:per_clean]
        out.append((pack, picked + clean))
    return out


def gen(args):
    from cli_budget import claude_p
    OUT.mkdir(parents=True, exist_ok=True)
    raw = {}
    for pack, items in select():
        msg = "Pack: " + json.dumps(pack_payload(pack), separators=(",", ":")) + "\nItems: " + json.dumps(
            [payload(it) for it in items], separators=(",", ":"))
        out = claude_p(SYSTEM, msg, model=args.model)
        m = re.search(r"\{.*\}", out, re.S)
        raw.update(json.loads(m.group(0)) if m else {})
        print(f"{len(raw)} items so far", flush=True)
    (OUT / "pilot_raw.json").write_text(json.dumps({"model": args.model, "terms": raw}, indent=1))


def score(_args):
    chosen = [(it, pack) for pack, items in select() for it in items]
    raw = json.loads((OUT / "pilot_raw.json").read_text())
    arm = AnttArm(load_config())
    det = arm.check_many([(it.id, it.case, it.argument, p) for it, p in chosen])
    items = [(it.id, it.case, it.argument, p, None, (raw["terms"][it.id]["C"], raw["terms"][it.id]["A"]))
             for it, p in chosen if it.id in raw["terms"]]
    cl = arm.check_many(items)
    rows = []
    for it, p in chosen:
        d, c = det[it.id], cl.get(it.id)
        rows.append({"id": it.id, "kind": it.kind, "cls": it.hetvabhasa, "det": sorted(d.failed),
                     "claude": None if c is None else sorted(c.failed), "claude_error": "" if c is None else c.error[:160]})
    fault = [r for r in rows if r["kind"] == "fault"]
    clean = [r for r in rows if r["kind"] != "fault"]
    ok = [r for r in rows if r["claude"] is not None and not r["claude_error"]]
    s = {"items": len(rows), "returned": sum(r["claude"] is not None for r in rows), "well_formed": len(ok),
         "ill_formed": sum(bool(r["claude_error"]) for r in rows),
         "agree_with_deterministic": sum(r["claude"] == r["det"] for r in ok),
         "claude_recall": sum(bool(r["claude"]) for r in fault if r in ok), "faults_well_formed": sum(r in ok for r in fault),
         "claude_false_alarms": sum(bool(r["claude"]) for r in clean if r in ok), "clean_well_formed": sum(r in ok for r in clean),
         "det_recall": sum(bool(r["det"]) for r in fault), "faults": len(fault),
         "det_false_alarms": sum(bool(r["det"]) for r in clean), "clean": len(clean)}
    (OUT / "pilot_scored.json").write_text(json.dumps({"summary": s, "rows": rows}, indent=1))
    print(json.dumps(s, indent=1))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["gen", "score"])
    ap.add_argument("--model", default="claude-sonnet-5-5")
    a = ap.parse_args()
    gen(a) if a.mode == "gen" else score(a)
