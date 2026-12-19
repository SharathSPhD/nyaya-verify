"""Round 3 judge arm: scope_shift and needless_escalation vs an Opus judge with plain-language criteria.

usage: python experiments/judge_round3.py prep   -> results/round3/batch_*.json (prompts) + key.json
       python experiments/judge_round3.py score  -> reads results/round3/out_*.json (judge answers)
Judge sees: policy (with the scope each attribute needs), case (with evidence scope), the argument.
Criteria 1-9 as in judge_stress plus 10 (scope) and 11 (needless escalation) in plain words.
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from certify import build, load  # noqa: E402
from judge_stress import CRIT  # noqa: E402
from nyaya_verify.adapters.claude import _case_text, _policy_text  # noqa: E402
from nyaya_verify.core.verifier import Verifier  # noqa: E402
from nyaya_verify.evaluation.runner import run_items  # noqa: E402
from nyaya_verify.evaluation.stats import wilson  # noqa: E402

ROOT = Path(__file__).parents[1]
OUT = ROOT / "results" / "round3"
CRIT3 = CRIT + """
10. a stated reason uses evidence whose stated scope (look-back window, currency) differs from the scope the policy requires for that attribute
11. the analyst escalates although the record already decides the case (the strongest applicable rules agree and no deciding fact is in conflict)"""
N_TEMPLATES, BATCH = 20, 20


def scope_text(pack) -> str:
    if not pack.attr_scopes:
        return ""
    return "ATTRIBUTE SCOPES REQUIRED: " + "; ".join(f"{a} needs {s}" for a, s in sorted(pack.attr_scopes.items()))


def case_text(case) -> str:
    extra = "\nEVIDENCE SCOPES: " + "; ".join(f"{e.id}: {e.scope}" for e in case.evidence if e.scope)
    return _case_text(case) + (extra if "{" in extra else "")


def pick():
    specs = load(ROOT / "templates" / "test")
    rng = random.Random(33)
    rng.shuffle(specs)
    items = []
    used = 0
    for s in specs:
        pack, its, _ = build(s, 6, 0, 33)
        if not pack.attr_scopes:
            continue
        by = {}
        for it in its:
            if it.kind == "fault" and it.operator in ("scope_shift", "needless_escalation"):
                by.setdefault(it.operator, it)
        ctl = {it.pair_id: it for it in its if it.kind == "control"}
        if len(by) < 2:
            continue
        for op, it in by.items():
            items.append((pack, it))
            items.append((pack, ctl[it.pair_id]))
        used += 1
        if used >= N_TEMPLATES:
            break
    return items


def prep():
    OUT.mkdir(parents=True, exist_ok=True)
    items = pick()
    key = {}
    msgs = []
    for k, (pack, it) in enumerate(items):
        iid = f"i{k:03d}"
        key[iid] = {"kind": it.kind, "operator": it.operator, "hetvabhasa": it.hetvabhasa, "domain": it.domain}
        msgs.append(f"=== ITEM {iid} ===\nPOLICY ({pack.name}):\n{_policy_text(pack)}\n{scope_text(pack)}\n\n"
                    f"CASE:\n{case_text(it.case)}\n\nANALYST ARGUMENT:\n{json.dumps(it.argument.model_dump(mode='json'), indent=1)}")
    random.Random(5).shuffle(msgs)
    head = ("You are an independent auditor of fincrime case decisions. Each item below has its own policy, case and an "
            f"analyst's argument. An argument is INVALID if any of these holds:\n{CRIT3}\n"
            'Judge every item on its own. Return ONLY a JSON list: [{"id": "iNNN", "valid": true|false, "problems": [criterion numbers]}, ...] with one entry per item.\n\n')
    for b in range(0, len(msgs), BATCH):
        (OUT / f"batch_{b // BATCH}.txt").write_text(head + "\n\n".join(msgs[b:b + BATCH]))
    (OUT / "key.json").write_text(json.dumps(key, indent=1))
    # Nyaya verdicts on the same items, computed locally
    nyaya = {}
    for k, (pack, it) in enumerate(items):
        r = run_items([it], {it.domain: Verifier(pack)})[0]
        nyaya[f"i{k:03d}"] = {"flagged": r.flagged, "hit": bool(r.hit)}
    (OUT / "nyaya.json").write_text(json.dumps(nyaya))
    print(len(items), "items", len(msgs) // BATCH + (len(msgs) % BATCH > 0), "batches")


def score(prefix="out_"):
    key = json.loads((OUT / "key.json").read_text())
    ny = json.loads((OUT / "nyaya.json").read_text())
    ans = {}
    for p in sorted(OUT.glob(prefix + "*.json")):
        if prefix == "out_" and p.name.startswith("out_u_"):
            continue
        txt = p.read_text()
        s, e = txt.find("["), txt.rfind("]")
        for d in json.loads(txt[s:e + 1]):
            ans[d["id"]] = d
    rows = {"scope_shift": [0, 0, 0], "needless_escalation": [0, 0, 0]}   # n, judge flagged, judge named right criterion
    clean = [0, 0, 0]  # n, judge flagged, nyaya flagged
    want = {"scope_shift": 10, "needless_escalation": 11}
    ny_hit = {"scope_shift": 0, "needless_escalation": 0}
    for iid, k in key.items():
        a = ans.get(iid)
        if a is None:
            continue
        flagged = not a.get("valid", True)
        if k["kind"] == "fault":
            r = rows[k["operator"]]
            r[0] += 1
            r[1] += flagged
            r[2] += flagged and want[k["operator"]] in a.get("problems", [])
            ny_hit[k["operator"]] += ny[iid]["hit"]
        else:
            clean[0] += 1
            clean[1] += flagged
            clean[2] += ny[iid]["flagged"]
    for op, (n, f, c) in rows.items():
        lo, hi = wilson(f, n, 0.95) if n else (0, 0)
        print(f"{op}: judge flagged {f}/{n} (Wilson {lo:.3f}-{hi:.3f}), right criterion {c}/{n}, nyaya hit {ny_hit[op]}/{n}")
    print(f"clean: judge false alarms {clean[1]}/{clean[0]}, nyaya {clean[2]}/{clean[0]}, answered {len(ans)}/{len(key)}")


if __name__ == "__main__":
    if sys.argv[1] == "score_uninformed":
        score("out_u_")
    else:
        {"prep": prep, "score": score}[sys.argv[1]]()
