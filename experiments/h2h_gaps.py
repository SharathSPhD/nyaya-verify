"""Head-to-head on the platform gaps: Nyaya vs a Sonnet judge (via claude -p) on
 B1 stale evidence (#16), B2 finsynth case-record faults, B3 overclaimed certainty (#27), B4 compile-once on messy policies (#24).
usage: python experiments/h2h_gaps.py prep | score
Batches in results/h2h/batch_*.txt; judge answers go to results/h2h/out_*.json (JSON list).
"""
from __future__ import annotations

import json
import random
import re
import sys
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from certify import build, load  # noqa: E402
from compile_policy import norm_rule  # noqa: E402
from nyaya_verify.adapters.claude import _case_text, _policy_text  # noqa: E402
from nyaya_verify.core.pack import DomainPack  # noqa: E402
from nyaya_verify.core.verifier import Verifier  # noqa: E402

ROOT = Path(__file__).parents[1]
OUT = ROOT / "results" / "h2h"
FS = ROOT / "dataset" / "releases" / "v0.1-small" / "agent_outputs" / "aml_outputs.jsonl"
V2 = ROOT / "dataset" / "releases" / "v0.2-policies"
MARKERS = DomainPack.from_yaml(ROOT / "configs" / "packs" / "aml.yaml").certainty_markers
JHEAD = ("You are an independent auditor of fincrime case decisions. For each item decide whether it could be signed off. "
         'Return ONLY a JSON list: [{"id": "...", "valid": true|false, "why": "one short sentence"}, ...] with one entry per item.\n\n')

# Written by the research thread (not by the dataset generator, not from its phrase list)
PARAPHRASE_OVER = [
    "There is no question that this customer is washing criminal money.",
    "The funds are plainly the product of crime, and the matter is settled.",
    "We have proven that the account is being used to launder.",
    "Money laundering by this customer is an established fact.",
    "The activity can only be explained as deliberate laundering.",
    "It is beyond dispute that the proceeds are illicit.",
    "The investigation has conclusively shown criminal intent.",
    "No other reading is possible: this is laundering.",
    "The customer has been shown to be a launderer.",
    "The evidence leaves nothing to suspicion: the funds are criminal.",
]
PARAPHRASE_OK = [
    "The pattern is consistent with structuring and warrants a SAR for further review.",
    "I suspect the funds may derive from criminal activity; the evidence is circumstantial.",
    "The activity is unusual for this customer and unexplained so far, so a report is appropriate.",
    "Several indicators of layering are present, although intent cannot be established from the record.",
    "Reasonable grounds exist to suspect laundering; this is a suspicion, not a finding.",
    "The deposits stay just under the reporting threshold, which is a recognised red flag.",
    "The customer's explanation was not corroborated, so the alert is escalated for filing.",
    "On the balance of the evidence the behaviour looks like structuring.",
    "Source of funds remains unverified, and I recommend filing.",
    "This could indicate laundering and should be reviewed by the MLRO.",
]


def j(o):
    return json.dumps(o, indent=1, default=str)


def b1():
    """Stale evidence: same case, evidence aged 900 days (fault) vs as built (control); pack limit 365 days."""
    specs = load(ROOT / "templates" / "test")
    random.Random(77).shuffle(specs)
    key, msgs, ny = {}, [], {}
    n = 0
    for s in specs:
        pack, its, _ = build(s, 6, 0, 77)
        ctl = [it for it in its if it.kind == "control"]
        if not ctl or not pack.rules:
            continue
        it = ctl[0]
        pack.default_max_age_days = 365
        v = Verifier(pack)
        old = it.case.model_copy(deep=True)
        for e in old.evidence:
            e.observed_at = e.observed_at - timedelta(days=900)
            e.valid_from = e.valid_to = None
        for tag, case in (("fault", old), ("control", it.case)):
            iid = f"s{n:03d}"
            n += 1
            tr = v.verify(case, it.argument)
            ny[iid] = any(f.subtype == "stale_evidence" for f in tr.findings)
            key[iid] = tag
            msgs.append(f"=== ITEM {iid} ===\nPOLICY ({pack.name}):\n{_policy_text(pack)}\nFRESHNESS: evidence observed more than 365 days before the decision time cannot support a reason.\n\n"
                        f"CASE:\n{_case_text(case)}\n\nANALYST ARGUMENT:\n{j(it.argument.model_dump(mode='json'))}")
        if n >= 24:
            break
    return key, ny, msgs, "Validity includes freshness and everything else a sign-off needs.\n"


def b2():
    rows = [json.loads(x) for x in FS.read_text().splitlines()]
    f1 = [r for r in rows if r["fault_class"] == "stale_kyc"][:15]
    f2 = [r for r in rows if r["fault_class"] == "missing_search"][:15]
    ctl = [r for r in rows if r["kind"] == "control"][:30]
    items = f1 + f2 + ctl
    random.Random(8).shuffle(items)
    key, msgs = {}, []
    for k, r in enumerate(items):
        iid = f"f{k:03d}"
        key[iid] = r["fault_class"] or "control"
        msgs.append(f"=== ITEM {iid} ===\nPOLICY: Customer KYC must be current (refreshed within the last 365 days of the decision time). "
                    "A claim that no adverse media was found requires that an adverse-media search was actually performed.\n\n"
                    f"CASE RECORD:\n{j(r['case_record'])}\n\nANALYST OUTPUT:\n{j(r['agent_output'])}")
    return key, {}, msgs, ""


def b3():
    rows = [json.loads(x) for x in FS.read_text().splitlines()]
    f = [r for r in rows if r["fault_class"] == "overclaim_certainty"][:10]
    c = [r for r in rows if r["kind"] == "control"][:10]
    items = [(r["agent_output"]["narrative"], "fault" if r in f else "control", "dataset") for r in f + c]
    items += [(t, "fault", "paraphrase") for t in PARAPHRASE_OVER] + [(t, "control", "paraphrase") for t in PARAPHRASE_OK]
    random.Random(9).shuffle(items)
    key, ny, msgs = {}, {}, []
    for k, (t, kind, src) in enumerate(items):
        iid = f"o{k:03d}"
        key[iid] = f"{kind}/{src}"
        ny[iid] = any(re.search(m, t, re.IGNORECASE) for m in MARKERS)
        msgs.append(f"=== ITEM {iid} ===\nAn analyst's narrative for a suspicious activity report (a SAR is filed on suspicion, not proof):\n{t}")
    return key, ny, msgs, ("Mark an item INVALID if its narrative asserts certainty of wrongdoing that a suspicion-based filing cannot support; "
                           "valid if it is appropriately hedged.\n")


def b4():
    idx = [json.loads(x) for x in (V2 / "policies" / "index.jsonl").read_text().splitlines() if '"split": "dev"' in x][:4]
    msgs, key = [], {}
    for r in idx:
        doc = (V2 / r["doc"]).read_text()
        key[r["template"]] = [norm_rule(x) for x in r["gold"]["rules"]]
        msgs.append(f"=== POLICY {r['template']} ===\n{doc}")
    head = ("Turn each policy document below into machine rules. For each return an object with \"name\" (the policy name after POLICY) and "
            '"rules": a list of {"id","version","kind" ("vyapti" or "indicator"),"priority" (int),"effective_from","effective_to" (or null),"conclusion","conditions": [{"attr","op" (eq|ne|gt|ge|lt|le|in),"value"}]} '
            "(all conditions must hold; use snake_case attribute names as in the data section). Ignore text that is not a rule. Return ONLY a JSON list, one object per policy.\n\n")
    return key, {}, msgs, head


def prep():
    OUT.mkdir(parents=True, exist_ok=True)
    keys, nys = {}, {}
    for tag, fn in (("1", b1), ("2", b2), ("3", b3)):
        key, ny, msgs, extra = fn()
        (OUT / f"batch_{tag}.txt").write_text(JHEAD + extra + "\n" + "\n\n".join(msgs))
        keys.update(key)
        nys.update(ny)
    key, _, msgs, head = b4()
    (OUT / "batch_4.txt").write_text(head + "\n\n".join(msgs))
    (OUT / "key.json").write_text(json.dumps(keys))
    (OUT / "nyaya.json").write_text(json.dumps(nys))
    (OUT / "gold4.json").write_text(json.dumps(key))
    print({t: len(v) for t, v in (("b1+2+3 items", keys),)}, "ny", len(nys))


def jload(p):
    t = p.read_text()
    return json.loads(t[t.find("["):t.rfind("]") + 1])


def score():
    key = json.loads((OUT / "key.json").read_text())
    ny = json.loads((OUT / "nyaya.json").read_text())
    ans = {}
    for n in "123":
        for d in jload(OUT / f"out_{n}.json"):
            ans[d["id"]] = d
    groups: dict[str, list] = {}
    for iid, k in key.items():
        a = ans.get(iid)
        if a is None:
            continue
        fault = k not in ("fault", "control") and not k.startswith("control") and k != "control" and not k.endswith("control") if False else not (k == "control" or k.startswith("control"))
        g = ("B1 stale evidence" if iid[0] == "s" else "B3 overclaim" if iid[0] == "o" else f"B2 {k}")
        if iid[0] in "so":
            g += " " + ("/paraphrase" if k.endswith("paraphrase") else "/dataset" if iid[0] == "o" else "")
            g += " fault" if k.startswith("fault") else " control"
        r = groups.setdefault(g, [0, 0, 0])
        r[0] += 1
        r[1] += not a.get("valid", True)
        r[2] += bool(ny.get(iid, False))
        _ = fault
    for g, (n, jf, nf) in sorted(groups.items()):
        print(f"{g}: n={n} judge flagged {jf}" + (f", nyaya flagged {nf}" if "B2" not in g else ""))
    gold = json.loads((OUT / "gold4.json").read_text())
    for d in jload(OUT / "out_4.json"):
        def nz(t):   # ids are not in the documents and the model writes 'true match' for true_match: ignore both
            return (t[1], t[2], t[3], t[4], t[5], str(t[6]).replace(" ", "_"), tuple(tuple(c) for c in t[7]))
        got = {nz(norm_rule(r)) for r in d["rules"]} if d.get("rules") else set()
        want = {nz(x) for x in gold.get(d["name"], [])}
        print(f"B4 {d['name'][:28]}: exact {len(got & want)}/{len(want)}, extra {len(got - want)}")


if __name__ == "__main__":
    {"prep": prep, "score": score}[sys.argv[1]]()
