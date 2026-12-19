"""Fresh blind set (60 narratives, v0.4 seed-23 cases, different persona prompts): frozen checker v2 (no tuning on this set)
against author labels, plus a per-case listing for independent review. Judge verdicts for this set do not exist yet."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(ROOT / "src"))
import blind_faults2 as b2
import blind_hybrid as h

from nyaya_verify.narrative.claims import Ledger, check, tipping_off

O = ROOT / "results/blind2"


def envelope(p):
    t = json.loads(Path(p).read_text())["result"]
    return {d["id"]: d for d in json.loads(t[t.find("["):t.rfind("]") + 1])}


def main():
    items, tx, sch = b2.load2()
    t = (O / "author2_out.json").read_text()
    narr = {d["id"]: d for d in json.loads(t[t.find("["):t.rfind("]") + 1])}
    ext = {**envelope(O / "extract2_a_out.json"), **envelope(O / "extract2_b_out.json")}
    asg = json.loads((O / "assign.json").read_text())["flawed_assigned"]
    rows = []
    for i, r in enumerate(items):
        cid = f"d{i:03d}"
        if cid not in ext or cid not in narr:
            continue
        tt = [tx[x] for x in sch[r["scheme_id"]]["txn_ids"]]
        cr = r["case_record"]
        accts = {x["src_account"] for x in tt} | {x["dst_account"] for x in tt}
        searches = [x["type"] for x in cr["searches"]]
        led = Ledger(tt, cr["subject_account"], cr["kyc_as_of"], searches, set(), {{"sanctions": "sanctioned"}.get(x, x) for x in searches})
        f = check(h.claims_of(ext[cid], accts), led)
        classes = sorted({c for c, _ in f} | ({"tipping_off"} if tipping_off(narr[cid]["narrative"]) else set()))
        rows.append({"id": cid, "assigned_flawed": asg[cid], "author_flaw": narr[cid].get("flaw"), "nyaya": bool(classes), "classes": classes,
                     "detail": f, "text": narr[cid]["narrative"]})
    F = [x for x in rows if x["assigned_flawed"] and x["author_flaw"]]
    C = [x for x in rows if (not x["assigned_flawed"]) and not x["author_flaw"]]
    other = [x["id"] for x in rows if x not in F and x not in C]
    print(json.dumps({"extracted": len(ext), "authored": len(narr), "scored": len(F) + len(C), "faulty": len(F), "clean": len(C),
                      "nyaya_faulty_flagged": sum(x["nyaya"] for x in F), "nyaya_clean_flagged": sum(x["nyaya"] for x in C),
                      "ambiguous_label": other}, indent=1))
    (O / "fresh_scored.json").write_text(json.dumps(rows))


if __name__ == "__main__":
    main()
