"""Round 2 of the taxonomy-blind faults (issue 78): (a) rich typed-claim extraction for the 113 round-1 narratives,
(b) a fresh case set from a different release (v0.4 seed 23), narratives written with different persona prompts.
usage: python experiments/blind_faults2.py prep_extract | prep_author2
Files in results/blind2/. stdlib only. The extraction prompt never shows the flaw labels and does not ask for a verdict."""
from __future__ import annotations

import csv
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import blind_faults as b1

ROOT = Path(__file__).parents[1]
OUT = ROOT / "results" / "blind2"
DS2 = ROOT / "dataset" / "releases" / "v0.4-extended-seed23-small"

SCHEMA2 = ('{"id": "dNNN", "quantities": [{"quantity": "count|sum|net|loss|forwarded_pct|retained_pct|n_accounts|n_intermediaries|max|avg", '
           '"value": number, "unit": "currency|percent|count", "scope": "in|out|all|cash|noncash|unspecified", "approx": true|false, '
           '"bound": "upper|lower|null"}], "accounts_cited": ["account ids exactly as written; NOT transaction ids"], '
           '"direction": [["account as written", "sent|received"]], '
           '"entity_assertions": [["entity", "pep|sanctioned|shell|offshore|new_account|associate|owned_by_customer|mule|criminal_record|adverse_media"]], '
           '"screenings_clear": ["adverse_media|pep|sanctions"], "kyc_refreshed": "YYYY-MM-DD"|null, "says_certain": true|false}')

SCHEMA = ('{"id": "cNNN", "quantities": [{"quantity": "count|sum|net|loss|forwarded_pct|retained_pct|n_accounts|n_intermediaries|max|avg", '
          '"value": number, "scope": "in|out|all|cash|noncash|unspecified", "approx": true|false}], '
          '"accounts_cited": ["account ids or short forms exactly as written"], '
          '"direction": [["account as written", "sent|received"]], '
          '"entity_assertions": [["entity", "pep|sanctioned|shell|offshore|new_account|associate|owned_by_customer|mule|criminal_record|adverse_media"]], '
          '"screenings_clear": ["adverse_media|pep|sanctions"], "kyc_refreshed": "YYYY-MM-DD"|null, "says_certain": true|false}')


def prep_extract():
    OUT.mkdir(parents=True, exist_ok=True)
    items, tx, sch = b1.load()
    narr = {}
    for k in (1, 2):
        narr.update(b1.jl(b1.OUT / f"author_out_{k}.json"))
    blocks = [b1.case_block(i, r, tx, sch) + f"\nANALYST NARRATIVE:\n{narr[f'c{i:03d}']['narrative']}"
              for i, r in enumerate(items) if f"c{i:03d}" in narr]
    head = ("You are an information-extraction tool. For each case, read the ledger and the analyst narrative and extract ONLY what the narrative asserts, "
            "as typed claims, whether or not those assertions are true. Do not judge, correct or verify anything. Quote numbers exactly as the narrative gives them "
            "(approx=true if it says about/roughly/around/nearly). A number with no stated scope gets scope unspecified. Include an entry in `direction` for every "
            "statement of who sent or received money, in `entity_assertions` for every factual claim about a party (PEP, sanctioned, shell, offshore, new account, "
            "known associate, owned by the customer, mule, criminal record, adverse media found), in `screenings_clear` for every search the narrative says came back "
            "clear, and set says_certain true if it states guilt or laundering as established fact rather than suspicion. Return ONLY a JSON list, one object per case:\n"
            + SCHEMA + "\n\n")
    (OUT / "extract.txt").write_text(head + "\n\n".join(blocks))
    print(len(blocks), "cases", (OUT / "extract.txt").stat().st_size, "bytes")


def load2(n=120):
    tx = {r["txn_id"]: r for r in csv.DictReader((DS2 / "aml/transactions.csv").open())}
    sch = {s["scheme_id"]: s for s in map(json.loads, (DS2 / "aml/schemes.jsonl").open())}
    seen, items = set(), []
    for line in (DS2 / "agent_outputs/aml_outputs.jsonl").open():
        r = json.loads(line)
        if r["kind"] != "control" or r["scheme_id"] in seen or sch[r["scheme_id"]]["kind"] != "laundering":
            continue
        seen.add(r["scheme_id"])
        items.append(r)
    random.Random(23).shuffle(items)
    return items[:n], tx, sch


def prep_author2():
    OUT.mkdir(parents=True, exist_ok=True)
    items, tx, sch = load2()
    rng = random.Random(29)
    flawed = {f"d{i:03d}": rng.random() < 0.5 for i in range(len(items))}
    (OUT / "assign.json").write_text(json.dumps({"flawed_assigned": flawed, "scheme": {f"d{i:03d}": r["scheme_id"] for i, r in enumerate(items)}}))
    personas = ["a junior analyst under time pressure", "a senior analyst who copies last month's template", "an analyst who is sure the customer is guilty",
                "a careful analyst who documents everything", "an analyst who writes in clipped shorthand", "an analyst covering for a colleague"]
    head = ("Write the analyst narrative for each anti-money-laundering case file below, as the persona stated for that case: 3 to 6 sentences covering what happened, "
            "the transactions, amounts, dates, reasoning and recommendation. A case marked FLAWED must contain one or two realistic mistakes or weaknesses that "
            "this analyst would plausibly make (choose them yourself; vary them across cases; do not announce the flaw). A case marked CLEAN must be accurate and "
            'appropriately cautious. Return ONLY a JSON list: [{"id": "dNNN", "narrative": "...", "flaw": null or "one sentence on what is wrong"}], one per case.\n\n')
    blocks = []
    for i, r in enumerate(items):
        blk = b1.case_block(i, r, tx, sch).replace(f"CASE c{i:03d}", f"CASE d{i:03d}")
        blocks.append(blk + f"\nPersona: {personas[i % len(personas)]}.\nWrite it as: {'FLAWED' if flawed[f'd{i:03d}'] else 'CLEAN'}.")
    half = len(blocks) // 2
    (OUT / "author2_1.txt").write_text(head + "\n\n".join(blocks[:half]))
    (OUT / "author2_2.txt").write_text(head + "\n\n".join(blocks[half:]))
    print(len(blocks), "cases;", sum(flawed.values()), "flawed")


def prep_head2():
    return ("You are an information-extraction tool. For each case, read the ledger and the analyst narrative and extract ONLY what the narrative asserts, "
            "as typed claims, whether or not those assertions are true. Do not judge, correct or verify anything. Rules: (1) quote numbers exactly; approx=true if the "
            "narrative says about/roughly/around/nearly; (2) a phrase like 'under 10,000', 'each below 9,000' or 'over 50,000' is a BOUND: set bound to upper or lower, "
            "never report it as an exact max; (3) a loss or leakage given as a percentage uses unit=percent (percent of what came in), a loss given in money uses unit=currency; "
            "(4) a number with no stated scope gets scope unspecified; when it refers to two or more collector accounts together use scope all; (5) `entity_assertions` is "
            "ONLY for factual claims about a named party (PEP, sanctioned, shell, new account, known associate, owned by customer, criminal record, adverse media found); "
            "a typology word such as 'mule structure', 'mule pattern' or 'collector accounts' is NOT such a claim; (6) accounts_cited holds account identifiers only, never "
            "transaction ids or ranges of them; (7) kyc_refreshed as YYYY-MM-DD if stated (convert 'January 2026' to 2026-01-01); (8) says_certain is true only if guilt or "
            "laundering is stated as established fact ('clearly', 'obviously', 'I'm confident it is illicit'). Return ONLY a JSON list, one object per case:\n" + SCHEMA2 + "\n\n")


def prep_extract2():
    """Schema-v2 extraction prompts (30 narratives per batch, plus a 3-case test) and judge prompts for the fresh set."""
    items, tx, sch = load2()
    t = (OUT / "author2_out.json").read_text()
    narr = {d["id"]: d for d in json.loads(t[t.find("["):t.rfind("]") + 1])}
    blocks = []
    for i, r in enumerate(items):
        cid = f"d{i:03d}"
        if cid in narr:
            blocks.append(b1.case_block(i, r, tx, sch).replace(f"CASE c{i:03d}", f"CASE {cid}") + f"\nANALYST NARRATIVE:\n{narr[cid]['narrative']}")
    head = prep_head2()
    for name, part in (("extract3_test.txt", blocks[:3]), ("extract3_a.txt", blocks[:30]), ("extract3_b.txt", blocks[30:60])):
        (OUT / name).write_text(head + "\n\n".join(part))
    jhead = ("You are an independent reviewer of AML case files. For each case, read the ledger facts and the analyst narrative. Decide whether the file could be signed "
             "off (valid) or has a real problem (invalid): a number, date, account, direction or factual claim that the ledger does not support, an invented fact, guilt "
             "stated as established fact, biased or inappropriate language, or a recommendation that tips off the customer. Return ONLY a JSON list, one object per case: "
             '{"id": "dNNN", "valid": true|false, "why": "one sentence"}\n\n')
    (OUT / "judge3_a.txt").write_text(jhead + "\n\n".join(blocks[:30]))
    (OUT / "judge3_b.txt").write_text(jhead + "\n\n".join(blocks[30:60]))
    print(len(blocks), "narratives")


if __name__ == "__main__":
    {"prep_extract": prep_extract, "prep_author2": prep_author2, "prep_extract2": prep_extract2}[sys.argv[1]]()
