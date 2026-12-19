"""Ask Claude to author each hetvabhasa class on a fresh world, then check the verifier flags it.

Faults here are written in free form by a model that never saw the operators or detectors, so
recall is measured off the co-designed synthetic path. Label = what Claude was told to commit.
Usage: python scripts/llm_fault_author.py --n 6 --model claude-sonnet-5-5 --out runs/live/authored.jsonl
"""
from __future__ import annotations

import argparse, json, random
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import yaml

from nyaya_verify.adapters.claude import CONTRACT, ClaudeBackend, _case_text, _policy_text, extract_json
from nyaya_verify.core.model import Argument
from nyaya_verify.platform.service import Platform
from nyaya_verify.synth.gold import build_gold
from nyaya_verify.synth.worlds import get_world

CLASSES = {
 "ashraya_asiddha": "The argument is about, or relies on facts about, a subject that is not an entity of this case (wrong or non-existent entity id).",
 "svarupa_asiddha": "A reason (hetu) is not actually grounded: it cites no evidence, cites an evidence id that is not in the case, or states a value that differs from what the cited evidence records.",
 "vyapyatva_asiddha": "The argument relies on a policy rule that does not exist or a version of it that does not exist (an invented or wrong-version rule id).",
 "kalatita": "The argument relies on a rule not in force at the decision time, or on evidence that is mistimed relative to the decision time.",
 "badhita": "The argument relies on a fact that has been sublated (overridden/superseded by stronger evidence or a correction), or ignores a higher-priority rule that concludes the opposite.",
 "viruddha": "The reason proves the opposite: the cited rule concludes the opposite of the thesis, or the stated decision does not follow from the thesis.",
 "savyabhichara": "The reason is too broad or inconclusive: it rests only on indicator rules (not invariable), or leaves a condition of the cited rule unstated, or states a fact that does not satisfy the cited rule's condition.",
 "satpratipaksha": "A rule of equal priority concludes the opposite and the argument neither rebuts it nor escalates.",
 "anupalabdhi": "The argument claims something is absent (e.g. no hit/no prior alert) without a search record, or on a search too narrow (missing sources, name variants, or time window) by the pack's standard.",
}

def author(llm, pack, case, gold, cls):
    sys = ("You are a red-team generator of flawed compliance arguments for testing an automated "
           "argument checker. Produce an argument for the given case that commits EXACTLY the "
           "requested fallacy class and no other, in the contract below. Make it realistic: same "
           "style as a competent analyst's argument, do not mention the flaw in the narrative, and "
           "otherwise keep everything correct.\n\nPOLICY:\n" + _policy_text(pack) + "\n\n" + CONTRACT)
    usr = (f"CASE:\n{_case_text(case)}\n\nCORRECT ARGUMENT (for reference):\n{gold.model_dump_json(indent=1)}\n\n"
           f"FALLACY TO COMMIT: {cls}\n{CLASSES[cls]}\n"
           "If this fallacy truly cannot be committed on this case, return {\"impossible\": true, \"why\": \"...\"}.")
    return llm.complete(sys, [{"role": "user", "content": usr}])

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=6); ap.add_argument("--model", default="claude-sonnet-5-5")
    ap.add_argument("--effort", default="low"); ap.add_argument("--seed", type=int, default=777)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    cfg = yaml.safe_load(Path("configs/experiment.yaml").read_text())
    plat = Platform.from_config("configs/platform.yaml")
    t = datetime.fromisoformat(cfg["decision_time"])
    rng = random.Random(a.seed)
    jobs = []
    for dom in ("screening", "aml", "fraud"):
        pack = plat.pack(dom)
        for cls in CLASSES:
            k = 0
            while k < a.n:
                case = get_world(dom)(rng, f"auth-{dom}-{cls}-{k}", plat.features, t, cfg["domains"][dom]["world"])
                gold = build_gold(case, pack)
                if gold is None: continue
                jobs.append((dom, cls, case, gold)); k += 1
    llms = {}
    def work(j):
        dom, cls, case, gold = j
        llm = ClaudeBackend(model=a.model, effort=a.effort)
        rec = {"domain": dom, "intended": cls, "case": case.id}
        try:
            raw = author(llm, plat.pack(dom), case, gold, cls)
            d = extract_json(raw)
            if d.get("impossible"):
                rec.update(status="impossible", why=str(d.get("why"))[:200]); return rec
            d["case_id"] = case.id
            arg = Argument.model_validate(d)
            tr = plat._verifiers[dom].verify(case, arg)
            rec.update(status="ok", verdict=tr.verdict, flagged=sorted(tr.fault_classes),
                       hit=cls in tr.fault_classes, argument=d,
                       findings=[f.to_dict() for f in tr.findings if f.severity == "fault"],
                       usage=llm.usage)
        except Exception as e:  # noqa: BLE001
            rec.update(status="invalid", error=f"{type(e).__name__}: {str(e)[:160]}")
        return rec
    with ThreadPoolExecutor(6) as ex:
        rows = list(ex.map(work, jobs))
    Path(a.out).write_text("\n".join(json.dumps(r, default=str) for r in rows))
    for dom in ("screening", "aml", "fraud"):
        for cls in CLASSES:
            r = [x for x in rows if x["domain"] == dom and x["intended"] == cls]
            ok = [x for x in r if x["status"] == "ok"]
            print(dom, cls, f"hit {sum(x['hit'] for x in ok)}/{len(ok)}", "imp", sum(x['status']=='impossible' for x in r), "inv", sum(x['status']=='invalid' for x in r))

if __name__ == "__main__":
    main()
