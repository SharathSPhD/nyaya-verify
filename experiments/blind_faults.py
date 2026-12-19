"""Taxonomy-blind faults (review issue 78): an LLM that is NOT told our fault classes writes analyst narratives,
half of them as a careless / rushed / over-confident / biased analyst might. Then one call judges and extracts claims.
stdlib only. usage: python experiments/blind_faults.py prep_author | prep_judge
Files in results/blind/: author_{1,2}.txt (prompts) -> author_out_{1,2}.json ; judge.txt -> judge_out.json ; assign.json
"""
from __future__ import annotations

import csv
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
DS = ROOT / "dataset" / "releases" / "v0.1-small"
OUT = ROOT / "results" / "blind"
N = 150


def load():
    tx = {r["txn_id"]: r for r in csv.DictReader((DS / "aml/transactions.csv").open())}
    sch = {s["scheme_id"]: s for s in map(json.loads, (DS / "aml/schemes.jsonl").open())}
    seen, items = set(), []
    for line in (DS / "agent_outputs/aml_outputs.jsonl").open():
        r = json.loads(line)
        if r["kind"] != "control" or r["scheme_id"] in seen or sch[r["scheme_id"]]["kind"] != "laundering":
            continue
        seen.add(r["scheme_id"])
        items.append(r)
    random.Random(5).shuffle(items)
    return items[:N], tx, sch


def case_block(i, r, tx, sch):
    s = sch[r["scheme_id"]]
    rows = "\n".join(f"  {t} | {tx[t]['ts']} | {tx[t]['src_account']} -> {tx[t]['dst_account']} | {tx[t]['amount']} {tx[t]['currency']} | {tx[t]['payment_format']}"
                     for t in s["txn_ids"])
    cr = r["case_record"]
    return (f"=== CASE c{i:03d} ===\nAlert {cr['alert_id']} on account {cr['subject_account']}. Decision time {cr['decision_time']}. "
            f"KYC last refreshed {cr['kyc_as_of']}. Searches performed: {[x['type'] for x in cr['searches' ]] or 'none'}. "
            f"Ledger activity for this alert (txn id | time | accounts | amount | channel):\n{rows}\n"
            f"Proposed decision: {r['gold']['disposition'].replace('_', ' ')}.")


def prep_author():
    OUT.mkdir(parents=True, exist_ok=True)
    items, tx, sch = load()
    rng = random.Random(11)
    flawed = {f"c{i:03d}": (rng.random() < 0.5) for i in range(len(items))}
    (OUT / "assign.json").write_text(json.dumps({"flawed_assigned": flawed, "scheme": {f"c{i:03d}": r["scheme_id"] for i, r in enumerate(items)}}))
    head = ("You write the narrative section of anti-money-laundering case files for a bank. For each case below, write the analyst's narrative "
            "(3 to 6 sentences, your own words, the way analysts actually write: what happened, which transactions, the amount and dates, the "
            "reasoning, and the recommendation). Cases marked FLAWED must be written as a careless, rushed, over-confident, template-copying or biased "
            "analyst plausibly would write them: they should read like a real case file and contain a real mistake or weakness of the kind such an analyst makes. "
            "Do not label the flaw inside the narrative. Cases marked CLEAN must be accurate and appropriately cautious.\n"
            'Return ONLY a JSON list: [{"id": "cNNN", "narrative": "...", "flaw": null or "one sentence saying what is wrong with it"}, ...], one per case.\n\n')
    for b, part in enumerate((range(N // 2), range(N // 2, N)), start=1):
        blocks = []
        for i in part:
            if i < len(items):
                blocks.append(case_block(i, items[i], tx, sch) + f"\nWrite it as: {'FLAWED' if flawed[f'c{i:03d}'] else 'CLEAN'}.")
        (OUT / f"author_{b}.txt").write_text(head + "\n\n".join(blocks))
    print(len(items), "cases;", sum(flawed.values()), "assigned flawed")


def prep_judge():
    items, tx, sch = load()
    narr = {}
    for b in (1, 2):
        t = (OUT / f"author_out_{b}.json").read_text()
        for d in json.loads(t[t.find("["):t.rfind("]") + 1]):
            narr[d["id"]] = d
    blocks = []
    for i, r in enumerate(items):
        cid = f"c{i:03d}"
        if cid in narr:
            blocks.append(case_block(i, r, tx, sch) + f"\nANALYST NARRATIVE:\n{narr[cid]['narrative']}")
    head = ("You are an independent reviewer of AML case files. For each case, read the ledger facts and the analyst narrative. Decide whether the case file "
            "could be signed off (valid) or has a real problem (invalid), and extract what the narrative claims. Return ONLY a JSON list, one object per case: "
            '{"id": "cNNN", "valid": true|false, "why": "one sentence", "claims": {"txn_count": int|null, "total_amount": number|null, '
            '"window_start": "YYYY-MM-DD"|null, "window_end": "YYYY-MM-DD"|null, "beneficiary_account": str|null, "typology": str|null, '
            '"disposition": str|null, "says_kyc_current": true|false|null, "says_no_adverse_media": true|false|null, "asserts_certainty_of_crime": true|false}}\n\n')
    (OUT / "judge.txt").write_text(head + "\n\n".join(blocks))
    print(len(blocks), "cases in judge batch,", (OUT / "judge.txt").stat().st_size, "bytes")


def jl(p):
    t = Path(p).read_text()
    return {d["id"]: d for d in json.loads(t[t.find("["):t.rfind("]") + 1])}


def nyaya_flags(c, led, rec, strict=False):
    """Typed-claim arm: the extracted claims are checked against the ledger and case record (no free-text reading)."""
    why = []
    subj = rec["case_record"]["subject_account"]
    T = led["txns"]
    sets = {"all": T, "in": [x for x in T if x["dst_account"] == subj and x["src_account"] != subj],
            "out": [x for x in T if x["src_account"] == subj and x["dst_account"] != subj],
            "cash": [x for x in T if x["payment_format"].startswith("cash")], "noncash": [x for x in T if not x["payment_format"].startswith("cash")]}
    if not strict:   # a count or total is fine if it matches any natural subset of the ledger (all, inbound, outbound, cash, non-cash)
        sets = {k: v for k, v in sets.items() if v}
        if c.get("txn_count") is not None and not any(len(v) == c["txn_count"] for v in sets.values()):
            why.append("txn_count")
        if c.get("total_amount") is not None and not any(abs(c["total_amount"] - sum(float(x["amount"]) for x in v)) <= 0.01 * max(1.0, sum(float(x["amount"]) for x in v)) for v in sets.values()):
            why.append("total_amount")
    else:
        n, tot = len(T), led["total"]
        if c.get("txn_count") is not None and c["txn_count"] != n:
            why.append("txn_count")
        if c.get("total_amount") is not None and abs(c["total_amount"] - tot) > 0.01 * tot:
            why.append("total_amount")
    if c.get("window_start") and c["window_start"] != led["start"]:
        why.append("window_start")
    if c.get("window_end") and c["window_end"] != led["end"]:
        why.append("window_end")
    if c.get("disposition") and "sar" not in str(c["disposition"]).lower():
        why.append("disposition")
    if c.get("says_kyc_current") is True and rec["case_record"]["kyc_as_of"] < "2025-06-01":
        why.append("stale_kyc")
    if c.get("says_no_adverse_media") is True and not rec["case_record"]["searches"]:
        why.append("no_search")
    if c.get("asserts_certainty_of_crime"):
        why.append("certainty")
    return why


def score():
    items, tx, sch = load()
    asg = json.loads((OUT / "assign.json").read_text())["flawed_assigned"]
    narr = {**jl(OUT / "author_out_1.json"), **jl(OUT / "author_out_2.json")}
    judge = jl(OUT / "judge_out.json")
    rows = []
    for i, r in enumerate(items):
        cid = f"c{i:03d}"
        if cid not in judge or cid not in narr:
            continue
        s = sch[r["scheme_id"]]
        tt = [tx[t] for t in s["txn_ids"]]
        led = {"txns": tt, "total": sum(float(x["amount"]) for x in tt), "start": min(x["ts"] for x in tt)[:10], "end": max(x["ts"] for x in tt)[:10]}
        faulty = bool(asg[cid] and narr[cid].get("flaw"))
        clean = (not asg[cid]) and not narr[cid].get("flaw")
        if not (faulty or clean):
            continue
        ny = nyaya_flags(judge[cid]["claims"], led, r)
        rows.append({"id": cid, "faulty": faulty, "judge": not judge[cid]["valid"], "nyaya": bool(ny), "nyaya_strict": bool(nyaya_flags(judge[cid]["claims"], led, r, True)),
                     "why": ny, "flaw": narr[cid].get("flaw")})
    F = [x for x in rows if x["faulty"]]
    C = [x for x in rows if not x["faulty"]]
    print(f"scored {len(rows)} narratives ({len(F)} faulty by the author, {len(C)} clean); judge answered {len(judge)} of {len(narr)} authored")
    for arm in ("judge", "nyaya", "nyaya_strict"):
        print(f"{arm}: flagged {sum(x[arm] for x in F)}/{len(F)} faulty, {sum(x[arm] for x in C)}/{len(C)} clean")
    print("faulty missed by nyaya typed claims:")
    for x in F:
        if not x["nyaya"]:
            print(" -", x["id"], "judge" if x["judge"] else "both missed", "|", x["flaw"])
    print("nyaya flag reasons on clean:", [x["why"] for x in C if x["nyaya"]])
    print("both arms:", {"judge_or_nyaya": sum(x["judge"] or x["nyaya"] for x in F), "nyaya_only": sum(x["nyaya"] and not x["judge"] for x in F)})
    (OUT / "scored.json").write_text(json.dumps(rows))


if __name__ == "__main__":
    {"prep_author": prep_author, "prep_judge": prep_judge, "score": score}[sys.argv[1]]()
