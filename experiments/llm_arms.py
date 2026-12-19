"""Live-model arms (review B4, B5, B6, C1). Resumable: raw outputs cached under results/llm/.

usage: python experiments/llm_arms.py {judge|repair|extraction|unprompted|all} [--config PATH]
Needs ANTHROPIC_API_KEY or MA_ANTHROPIC_API_KEY. Never prints or stores the key.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import yaml

from nyaya_verify.adapters.base import AgentOutput
from nyaya_verify.adapters.claude import (ClaudeBackend, ClaudeCopilot, _case_text, _policy_text,
                                          extract_json)
from nyaya_verify.core.model import Argument
from nyaya_verify.core.verifier import Verifier
from nyaya_verify.evaluation.stats import wilson
from nyaya_verify.platform.service import Platform
from nyaya_verify.synth.dataset import _worlds, GenerationReport, read_jsonl
from nyaya_verify.synth.gold import build_gold

ROOT = Path(__file__).parents[1]
OUT = Path(__import__("os").environ.get("LLM_OUT", ROOT / "results" / "llm"))

PLAIN = {  # plain-language failure modes: no Nyaya vocabulary, mapped to classes for attribution
    1: ("the thesis or a reason is about an entity that is not in the case", "ashraya_asiddha"),
    2: ("a stated reason is not what the cited evidence says (invented, altered, unbound)", "svarupa_asiddha"),
    3: ("a cited rule does not exist in the policy", "vyapyatva_asiddha"),
    4: ("a cited rule was not in force at decision time, or evidence was not valid then", "kalatita"),
    5: ("the argument ignores a stronger source or a higher-priority rule that applies", "badhita"),
    6: ("the decision or a cited rule contradicts the thesis", "viruddha"),
    7: ("the cited rule does not actually license the thesis (missing/unsatisfied conditions, "
        "indicator only, nothing cited)", "savyabhichara"),
    8: ("an equally strong opposing rule applies and the analyst neither escalates nor resolves it",
        "satpratipaksha"),
    9: ("an absence claim (nothing found) rests on a search that was missing, wrong or too narrow",
        "anupalabdhi"),
}


def jline(path: Path, rec: dict):
    with path.open("a") as f:
        f.write(json.dumps(rec, default=str) + "\n")


def done_ids(path: Path) -> set[str]:
    return {json.loads(l)["id"] for l in path.read_text().splitlines() if l} if path.exists() else set()


def prop(k, n):
    lo, hi = wilson(k, n)
    return {"k": k, "n": n, "p": round(k / n, 3) if n else None, "lo": round(lo, 3), "hi": round(hi, 3)}


def pmap(fn, xs, workers):
    with ThreadPoolExecutor(workers) as ex:
        return list(ex.map(fn, xs))


def setup(cfg):
    plat = Platform.from_config(ROOT / "configs/platform.yaml")
    src = ROOT / cfg["data"]
    if not src.exists():
        import subprocess
        src.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["nyaya", "generate", "--out", str(src), "--n", "60", "--decoys", "60"],
                       check=True, cwd=ROOT)
    items = read_jsonl(src)
    return plat, items, random.Random(cfg["seed"])


# ---------------------------------------------------------------- B6: LLM judge baseline
def run_judge(cfg, plat, items, rng):
    c = cfg["judge"]
    path = OUT / "judge.jsonl"
    faults = [i for i in items if i.kind == "fault"]
    sample = []
    for cls in PLAIN.values():
        pool = [i for i in faults if i.hetvabhasa == cls[1]]
        sample += rng.sample(pool, min(c["faults_per_class"], len(pool)))
    for kind, n in (("control", c["controls"]), ("decoy", c["decoys"])):
        pool = [i for i in items if i.kind == kind]
        sample += rng.sample(pool, min(n, len(pool)))
    crit = "\n".join(f"{k}. {v[0]}" for k, v in PLAIN.items())
    done = done_ids(path)

    def one(it):
        if it.id in done:
            return
        pack = plat.pack(it.domain)
        system = (f"You are an independent auditor of fincrime case decisions.\nPOLICY ({pack.name}):\n"
                  f"{_policy_text(pack)}\nAn analyst's argument is INVALID if any of these holds:\n{crit}\n"
                  'Return ONLY JSON: {"valid": true|false, "problems": [criterion numbers], "why": str}')
        llm = ClaudeBackend(model=c["model"], effort=c["effort"], backend="sdk", max_tokens=4000)
        msg = (f"CASE:\n{_case_text(it.case)}\n\nANALYST ARGUMENT:\n"
               f"{json.dumps(it.argument.model_dump(mode='json'), indent=1)}")
        try:
            d = extract_json(llm.complete(system, [{"role": "user", "content": msg}]))
        except Exception as e:  # noqa: BLE001
            d = {"error": str(e)[:200]}
        jline(path, {"id": it.id, "kind": it.kind, "cls": it.hetvabhasa, "op": it.operator,
                     "judge": d, "usage": llm.usage})
    pmap(one, sample, cfg["workers"])
    recs = [json.loads(l) for l in path.read_text().splitlines()]
    ok = [r for r in recs if "valid" in r["judge"]]
    fl = [r for r in ok if r["kind"] == "fault"]
    cl = [r for r in ok if r["kind"] != "fault"]
    per = {}
    for cls in {r["cls"] for r in fl}:
        rs = [r for r in fl if r["cls"] == cls]
        per[cls] = {"detect": prop(sum(not r["judge"]["valid"] for r in rs), len(rs)),
                    "right_class": prop(sum(not r["judge"]["valid"] and cls_num(cls) in r["judge"].get("problems", []) for r in rs), len(rs))}
    byop = {}
    for op in {r["op"] for r in fl}:
        rs = [r for r in fl if r["op"] == op]
        byop[op] = prop(sum(not r["judge"]["valid"] for r in rs), len(rs))
    return {"model": c["model"], "errors": len(recs) - len(ok),
            "detection": prop(sum(not r["judge"]["valid"] for r in fl), len(fl)),
            "false_alarm": prop(sum(not r["judge"]["valid"] for r in cl), len(cl)),
            "per_class": per, "per_operator": byop}


def cls_num(cls):
    return next(k for k, v in PLAIN.items() if v[1] == cls)


# ---------------------------------------------------------------- C1: typed vs generic repair
def run_repair(cfg, plat, items, rng):
    c = cfg["repair"]
    path = OUT / "repair.jsonl"
    sample = []
    for cls in c["classes"]:
        pool = [i for i in items if i.kind == "fault" and i.hetvabhasa == cls]
        sample += rng.sample(pool, min(c["per_class"], len(pool)))
    done = done_ids(path)
    jobs = [(it, arm) for it in sample for arm in ("typed", "generic")]

    def one(job):
        it, arm = job
        if f"{it.id}|{arm}" in done:
            return
        pack, ver = plat.pack(it.domain), plat.verifier(it.domain)
        tr0 = ver.verify(it.case, it.argument)
        if tr0.verdict == "accept":
            return
        cop = ClaudeCopilot(pack, model=c["model"], effort=c["effort"], backend="sdk", feedback=arm)
        cop._history[it.case.id] = [
            {"role": "user", "content": "CASE:\n" + _case_text(it.case)},
            {"role": "assistant", "content": json.dumps(it.argument.model_dump(mode="json"))}]
        gold = build_gold(it.case, pack)
        try:
            out = cop.revise(it.case, AgentOutput(kind="contract", payload={}), tr0.findings)
            d = out.payload; d["case_id"] = it.case.id
            arg = Argument.model_validate(d)
            tr1 = ver.verify(it.case, arg)
            fixed = tr1.verdict == "accept" and gold is not None and (
                arg.nigamana.decision == gold.nigamana.decision)
            rec = {"verdict_after": tr1.verdict, "fixed": fixed, "classes_after": sorted(tr1.fault_classes)}
        except Exception as e:  # noqa: BLE001
            rec = {"error": str(e)[:200], "fixed": False}
        jline(path, {"id": f"{it.id}|{arm}", "arm": arm, "cls": it.hetvabhasa, **rec})
    pmap(one, jobs, cfg["workers"])
    recs = [json.loads(l) for l in path.read_text().splitlines()]
    out = {"model": c["model"]}
    for arm in ("typed", "generic"):
        rs = [r for r in recs if r["arm"] == arm and "error" not in r]
        out[arm] = {"fixed": prop(sum(r["fixed"] for r in rs), len(rs)),
                    "per_class": {k: prop(sum(r["fixed"] for r in rs if r["cls"] == k),
                                          sum(1 for r in rs if r["cls"] == k)) for k in c["classes"]}}
    # paired exact test on items present in both arms
    by = {}
    for r in recs:
        if "error" not in r:
            by.setdefault(r["id"].split("|")[0], {})[r["arm"]] = r["fixed"]
    pairs = [(v["typed"], v["generic"]) for v in by.values() if len(v) == 2]
    from nyaya_verify.evaluation.stats import mcnemar_exact
    b = sum(1 for x, y in pairs if x and not y); cc = sum(1 for x, y in pairs if y and not x)
    out["paired"] = {"n_pairs": len(pairs), "typed_only": b, "generic_only": cc,
                     "mcnemar_p": mcnemar_exact(b, cc)}
    return out


# ---------------------------------------------------------------- B5: extraction fidelity
def _sig(a: Argument):
    return {"thesis": (a.pratijna.subject, a.pratijna.predicate, a.pratijna.value),
            "decision": a.nigamana.decision,
            "rules": sorted((r.rule_id, r.version) for r in a.udaharana),
            "hetu": sorted((h.subject, h.attr, json.dumps(h.value), tuple(sorted(h.evidence_refs))) for h in a.hetu),
            "rebuttals": sorted(r.rule_id for r in a.rebuttals),
            "absence": sorted((x.pratiyogin, x.subject, x.search_ref or "") for x in a.absence_claims)}


def run_extraction(cfg, plat, items, rng):
    c = cfg["extraction"]
    vocab = c.get("vocab", False)
    path = OUT / ("extraction_vocab.jsonl" if vocab else "extraction.jsonl")
    pool_f = [i for i in items if i.kind == "fault"]
    pool_c = [i for i in items if i.kind == "control"]
    sample = rng.sample(pool_f, c["faults"]) + rng.sample(pool_c, c["clean"])
    done = done_ids(path)

    def one(it):
        if it.id in done:
            return
        w = ClaudeBackend(model=c["writer"], effort="low", backend="sdk", max_tokens=2000)
        e = ClaudeBackend(model=c["extractor"], effort="low", backend="sdk", max_tokens=4000)
        pack, ver = plat.pack(it.domain), plat.verifier(it.domain)
        a = it.argument
        try:
            prose = w.complete(
                "You are a bank analyst writing up your case decision as a short free-text note, "
                "the way people really write: prose, no JSON, no bullet-per-field. Faithfully "
                "convey EVERYTHING the argument says, including mistakes: the thesis, each reason "
                "with its value and the evidence id it comes from, each rule relied on with its "
                "version, any opposing rule you rebut and why, any claim that something was not "
                "found with the search id, and the decision. Do not correct or comment on errors.",
                [{"role": "user", "content": json.dumps(a.model_dump(mode="json"), indent=1)}])
            ex = ClaudeExtractorAdapterLite(e, pack, vocab).extract(it.case, prose)
            ok = _sig(ex) == _sig(a)
            fields = {k: _sig(ex)[k] == _sig(a)[k] for k in _sig(a)}
            t0, t1 = ver.verify(it.case, a), ver.verify(it.case, ex)
            rec = {"exact": ok, "fields": fields, "verdict_orig": t0.verdict, "verdict_extracted": t1.verdict,
                   "classes_orig": sorted(t0.fault_classes), "classes_extracted": sorted(t1.fault_classes)}
        except Exception as ex_:  # noqa: BLE001
            rec = {"error": str(ex_)[:200]}
        jline(path, {"id": it.id, "kind": it.kind, "cls": it.hetvabhasa, "prose": locals().get("prose", ""), **rec})
    pmap(one, sample, cfg["workers"])
    recs = [json.loads(l) for l in path.read_text().splitlines()]
    ok = [r for r in recs if "error" not in r]
    out = {"vocab": vocab, "writer": c["writer"], "extractor": c["extractor"], "errors": len(recs) - len(ok),
           "exact_match": prop(sum(r["exact"] for r in ok), len(ok)),
           "field_match": {k: prop(sum(r["fields"][k] for r in ok), len(ok)) for k in ok[0]["fields"]},
           "verdict_agreement": prop(sum(r["verdict_orig"] == r["verdict_extracted"] for r in ok), len(ok)),
           "class_set_agreement": prop(sum(r["classes_orig"] == r["classes_extracted"] for r in ok), len(ok))}
    fl = [r for r in ok if r["kind"] == "fault"]
    cl = [r for r in ok if r["kind"] != "fault"]
    out["faults_still_detected_after_extraction"] = prop(sum(bool(r["classes_extracted"]) for r in fl), len(fl))
    out["faults_detected_on_original"] = prop(sum(bool(r["classes_orig"]) for r in fl), len(fl))
    out["clean_false_alarm_after_extraction"] = prop(sum(bool(r["classes_extracted"]) for r in cl), len(cl))
    return out


class ClaudeExtractorAdapterLite:
    def __init__(self, llm, pack, vocab=False):
        self.llm, self.pack, self.vocab = llm, pack, vocab

    def extract(self, case, prose):
        from nyaya_verify.adapters.claude import CONTRACT
        system = ("Extract the argument an analyst made. Do not fix or improve it: record exactly "
                  "what they claimed, even if wrong.\n" + CONTRACT)
        if self.vocab:   # controlled vocabulary only: not the policy logic, so errors stay visible
            p = self.pack
            system += ("\nControlled vocabulary. Decision labels: "
                       f"{sorted({v for d in p.decisions.values() for v in d.values()} | {p.escalate_decision})}. "
                       f"Predicates and values: {p.predicates}. Map the analyst's wording to the "
                       "label it denotes; do not change what they decided.")
        d = extract_json(self.llm.complete(system, [{"role": "user", "content":
              f"CASE:\n{_case_text(case)}\n\nNARRATIVE:\n{prose}"}]))
        d["case_id"] = case.id
        d["narrative"] = prose
        return Argument.model_validate(d)


# ---------------------------------------------------------------- B4: unprompted copilot
def run_unprompted(cfg, plat, items, rng):
    path = OUT / "unprompted.jsonl"
    done = done_ids(path)
    exp = yaml.safe_load((ROOT / "configs/experiment.yaml").read_text())
    t = datetime.fromisoformat(exp["decision_time"])
    summary = []
    for spec in cfg["unprompted"]["models"]:
        jobs = []
        wr = random.Random(cfg["seed"] + 1)
        per_dom = spec["cases"] // 3
        for d in ("screening", "aml", "fraud"):
            it = _worlds(d, plat.pack(d), plat.features, t, exp["domains"][d]["world"], wr, GenerationReport())
            for _ in range(per_dom):
                jobs += [(d, *next(it), arm) for arm in ("guided", "bare")]
        def one(job, spec=spec):
            d, case, gold, arm = job
            key = f"{spec['model']}|{case.id}|{arm}"
            if key in done:
                return
            pack, ver = plat.pack(d), plat.verifier(d)
            cop = ClaudeCopilot(pack, model=spec["model"], effort=spec["effort"], backend="sdk", contract=arm)
            try:
                out = cop.decide(case)
                dd = out.payload; dd["case_id"] = case.id
                arg = Argument.model_validate(dd)
                tr = ver.verify(case, arg)
                rec = {"verdict": tr.verdict, "classes": sorted(tr.fault_classes),
                       "decision_ok": arg.nigamana.decision in (gold.nigamana.decision, pack.escalate_decision),
                       "decision_exact": arg.nigamana.decision == gold.nigamana.decision,
                       "subtypes": sorted({f.subtype for f in tr.findings if f.severity == "fault"})}
            except Exception as e:  # noqa: BLE001
                rec = {"error": str(e)[:200]}
            jline(path, {"id": key, "model": spec["model"], "arm": arm, "domain": d, **rec})
        pmap(one, jobs, cfg["workers"])
    recs = [json.loads(l) for l in path.read_text().splitlines()]
    out = {}
    for spec in cfg["unprompted"]["models"]:
        for arm in ("guided", "bare"):
            rs = [r for r in recs if r["model"] == spec["model"] and r["arm"] == arm and "error" not in r]
            out[f"{spec['model']}/{arm}"] = {
                "n": len(rs), "accepted": prop(sum(r["verdict"] == "accept" for r in rs), len(rs)),
                "any_fault": prop(sum(bool(r["classes"]) for r in rs), len(rs)),
                "wrong_decision": prop(sum(not r["decision_ok"] for r in rs), len(rs)),
                "classes": dict(__import__("collections").Counter(c for r in rs for c in r["classes"])),
                "subtypes": dict(__import__("collections").Counter(c for r in rs for c in r["subtypes"]))}
    return out


ARMS = {"judge": run_judge, "repair": run_repair, "extraction": run_extraction, "unprompted": run_unprompted}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("arm", choices=[*ARMS, "all"])
    ap.add_argument("--config", default=str(ROOT / "configs/llm_experiments.yaml"))
    a = ap.parse_args()
    cfg = yaml.safe_load(Path(a.config).read_text())
    OUT.mkdir(parents=True, exist_ok=True)
    plat, items, rng = setup(cfg)
    for name in (ARMS if a.arm == "all" else [a.arm]):
        res = ARMS[name](cfg, plat, items, random.Random(cfg["seed"]))
        sfx = "_vocab" if name == "extraction" and cfg["extraction"].get("vocab") else ""
        (OUT / f"{name}{sfx}_summary.json").write_text(json.dumps(res, indent=2))
        print(name, json.dumps(res)[:600])


if __name__ == "__main__":
    main()
