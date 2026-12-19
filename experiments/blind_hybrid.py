"""Verification-layer arms on LLM-written analyst narratives (round-1 set, issue 78): typed-claims checker v2
(src/nyaya_verify/narrative/claims.py + tipping-off lexicon) vs the Sonnet judge vs the verifier-then-judge hybrid
(verifier first; the judge is only consulted on cases the verifier does not flag).
Inputs: results/blind/{author_out_*,judge_out}.json, results/blind2/extract_out*.json (typed claims, start-truncated:
parsed object by object; ids missing from both files are not scored). Labels are the author's (not independent): see report.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).parent))
import blind_faults as b1

from nyaya_verify.narrative.claims import Claims, Ledger, Quantity, check, tipping_off


def parse_objs(path):
    t = Path(path).read_text()
    out = {}
    for m in re.finditer(r'\{"id":\s*"(c\d+)"', t):
        depth, i, in_s, esc = 0, m.start(), False, False
        for j in range(i, len(t)):
            ch = t[j]
            if in_s:
                esc = (not esc and ch == "\\")
                if ch == '"' and not esc:
                    in_s = False
                continue
            if ch == '"':
                in_s = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    try:
                        out[m.group(1)] = json.loads(t[i:j + 1])
                    except json.JSONDecodeError:
                        pass
                    break
    return out


def digits(a):
    return re.sub(r"\D", "", str(a)).lstrip("0")


def resolve(a, accts):
    d = digits(a)
    if not d:
        return a
    hit = [x for x in accts if digits(x).endswith(d) or d.endswith(digits(x))]
    return hit[0] if len(hit) == 1 else (a if not hit else hit[0])


def claims_of(o, accts):
    return Claims(
        quantities=[Quantity(q["quantity"], float(q["value"]), q.get("scope", "unspecified"), bool(q.get("approx")), q.get("bound") or None, q.get("unit") or "currency")
                    for q in o.get("quantities", []) if q.get("value") is not None],
        accounts_cited=[resolve(a, accts) for a in o.get("accounts_cited", [])],
        direction=[(resolve(a, accts), d) for a, d in o.get("direction", [])],
        entity_assertions=[(e, a) for e, a in o.get("entity_assertions", [])],
        screenings_clear=list(o.get("screenings_clear", [])), kyc_refreshed=o.get("kyc_refreshed"), says_certain=bool(o.get("says_certain")))


def main():
    items, tx, sch = b1.load()
    narr = {**b1.jl(b1.OUT / "author_out_1.json"), **b1.jl(b1.OUT / "author_out_2.json")}
    judge = b1.jl(b1.OUT / "judge_out.json")
    asg = json.loads((b1.OUT / "assign.json").read_text())["flawed_assigned"]
    ext = {**parse_objs(ROOT / "results/blind2/extract_out_try1.json"), **parse_objs(ROOT / "results/blind2/extract_out.json")}
    rows = []
    for i, r in enumerate(items):
        cid = f"c{i:03d}"
        if cid not in ext or cid not in narr or cid not in judge:
            continue
        faulty = bool(asg[cid] and narr[cid].get("flaw"))
        clean = (not asg[cid]) and not narr[cid].get("flaw")
        if not (faulty or clean):
            continue
        s = sch[r["scheme_id"]]
        tt = [tx[t] for t in s["txn_ids"]]
        cr = r["case_record"]
        accts = {x["src_account"] for x in tt} | {x["dst_account"] for x in tt}
        searches = [x["type"] for x in cr["searches"]]
        meta = {{"sanctions": "sanctioned"}.get(x, x) for x in searches}
        led = Ledger(tt, cr["subject_account"], cr["kyc_as_of"], searches, set(), meta)
        f = check(claims_of(ext[cid], accts), led)
        tip = tipping_off(narr[cid]["narrative"])
        classes = sorted({c for c, _ in f} | ({"tipping_off"} if tip else set()))
        rows.append({"id": cid, "faulty": faulty, "judge": not judge[cid]["valid"], "nyaya": bool(classes), "classes": classes,
                     "flaw": narr[cid].get("flaw")})
    F = [x for x in rows if x["faulty"]]
    C = [x for x in rows if not x["faulty"]]
    rep = {"scored": len(rows), "faulty": len(F), "clean": len(C)}
    for arm in ("judge", "nyaya"):
        rep[arm] = {"faulty_flagged": sum(x[arm] for x in F), "clean_flagged": sum(x[arm] for x in C)}
    rep["hybrid"] = {"faulty_flagged": sum(x["nyaya"] or x["judge"] for x in F), "clean_flagged": sum(x["nyaya"] or x["judge"] for x in C),
                     "judge_calls_saved": sum(x["nyaya"] for x in rows), "judge_calls_total": len(rows)}
    rep["nyaya_only_catches"] = sum(x["nyaya"] and not x["judge"] for x in F)
    rep["missed_by_nyaya"] = [(x["id"], x["flaw"]) for x in F if not x["nyaya"]]
    rep["clean_flag_classes"] = [(x["id"], x["classes"]) for x in C if x["nyaya"]]
    print(json.dumps(rep, indent=1))
    (ROOT / "results/blind2/hybrid_scored.json").write_text(json.dumps(rows))


if __name__ == "__main__":
    main()
