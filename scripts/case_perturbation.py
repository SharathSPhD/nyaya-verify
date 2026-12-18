"""Round 2: faults that live in the case record, confirmed by an oracle that is not the verifier.

perturb: Claude edits a world's evidence/search records so the (unchanged) gold argument becomes
         faulty in a named class (or stays valid: benign control). The oracle judges the result from
         world semantics (record resolution, evidence validity windows, rule satisfaction, search
         adequacy) and never calls the detectors. Recall is counted only on oracle-confirmed
         (item, class) pairs.
harden:  Claude adds realistic traps to a world (corrections, conflicting sources, near-threshold
         values) while keeping it decidable; the Opus copilot then decides it through the platform.
         The oracle judges the copilot's argument and decision.
"""
from __future__ import annotations

import argparse, json, random
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

import yaml

from nyaya_verify.adapters.claude import ClaudeBackend, _case_text, _policy_text, extract_json
from nyaya_verify.core.facts import resolve_record
from nyaya_verify.core.model import Argument, Case, Evidence, SearchRecord
from nyaya_verify.platform.service import Platform
from nyaya_verify.synth.gold import build_gold
from nyaya_verify.synth.worlds import get_world

TASKS = {
 "badhita": "Add (or change) evidence so that a later or higher-precedence source overrides the value that at least one of the argument's reasons (hetu) relies on: same subject and attribute, a different value, observed before the decision time and valid. Do not edit the argument.",
 "kalatita": "Make the evidence cited by at least one reason mistimed relative to the decision time: observed after the decision time, or expired (valid_to before the decision time). Do not edit the argument.",
 "satpratipaksha": "Add evidence so that a DIFFERENT policy rule of the same priority as the rule the argument cites, concluding the opposite, also has all its conditions satisfied, while the cited rule stays satisfied. Evidence must be observed before the decision time and valid. Do not edit the argument.",
 "anupalabdhi": "Change a search record that one of the argument's absence claims points to so it is too weak by the pack's absence_requirements (drop a required source, fewer name variants, a shorter window, or a search that ended long before the decision time). Do not edit the argument.",
 "benign": "Make cosmetic or irrelevant changes only: add an unrelated evidence item about another attribute, or restate an existing fact with the same value. The argument must remain fully valid.",
}
OUT_FMT = ('Return ONLY a JSON object {"evidence": [...], "searches": [...]} with the COMPLETE new lists, '
           'in the same item format as the case. Keep ids of unchanged items. If impossible on this case return '
           '{"impossible": true, "why": "..."}.')


def inadequate(s, req, t):
    return (not set(req.sources) <= set(s.sources) or s.variants_checked < req.min_variants
            or (req.window_days and s.window_from > t - timedelta(days=req.window_days))
            or s.window_to < t - timedelta(days=1))


def oracle(case: Case, arg: Argument, pack) -> set[str]:
    """Classes the argument really commits on this case, by world semantics only."""
    rec, t, out = resolve_record(case, pack), case.decision_time, set()
    for h in arg.hetu:
        if any(e.value == h.value for e in rec.sublated(h.subject, h.attr)) and rec.value(h.subject, h.attr) != h.value:
            out.add("badhita")
        for eid in h.evidence_refs:
            ev = case.evidence_by_id(eid)
            if ev is not None and not ev.valid_at(t):
                out.add("kalatita")
    store = pack.rule_store()
    cited = [store.get(r.rule_id, r.version) for r in arg.udaharana]
    cited = [r for r in cited if r is not None]
    if cited:
        top = max(r.priority for r in cited)
        facts = rec.values_for(arg.pratijna.subject)
        rebutted = {b.rule_id for b in arg.rebuttals}
        for r in store.in_force(t):
            if (r.priority == top and r.conclusion.predicate == arg.pratijna.predicate
                    and r.conclusion.value != arg.pratijna.value and r.satisfied_by(facts)
                    and r.id not in rebutted and arg.nigamana.decision != pack.escalate_decision):
                out.add("satpratipaksha")
    for a in arg.absence_claims:
        req = pack.absence_requirements.get(a.pratiyogin)
        s = case.search_by_id(a.search_ref) if a.search_ref else None
        if req and s and inadequate(s, req, t):
            out.add("anupalabdhi")
    return out


def with_records(case: Case, d: dict) -> Case:
    c = case.model_copy(deep=True)
    c.evidence = [Evidence.model_validate(e) for e in d["evidence"]]
    c.searches = [SearchRecord.model_validate(s) for s in d["searches"]]
    return c


def perturb_job(llm, plat, dom, cls, case, gold):
    pack = plat.pack(dom)
    sys = ("You edit synthetic compliance case records to test an argument checker. Follow the task exactly. "
           "Use ISO timestamps like the case.\n\nPOLICY:\n" + _policy_text(pack) + "\n\n" + OUT_FMT)
    usr = f"CASE:\n{_case_text(case)}\n\nARGUMENT:\n{gold.model_dump_json(indent=1)}\n\nTASK: {TASKS[cls]}"
    rec = {"domain": dom, "intended": cls, "case": case.id}
    try:
        d = extract_json(llm.complete(sys, [{"role": "user", "content": usr}]))
        if d.get("impossible"):
            rec.update(status="impossible", why=str(d.get("why"))[:160]); return rec
        new = with_records(case, d)
        arg = gold.model_copy(deep=True)
        tr = plat._verifiers[dom].verify(new, arg)
        orc = oracle(new, arg, pack)
        still_correct = (lambda g: g is not None and g.pratijna.value == arg.pratijna.value)(build_gold(new, pack))
        rec.update(status="ok", oracle=sorted(orc), flagged=sorted(tr.fault_classes), verdict=tr.verdict,
                   gold_still_correct=still_correct, usage=llm.usage)
    except Exception as e:  # noqa: BLE001
        rec.update(status="invalid", error=f"{type(e).__name__}: {str(e)[:160]}")
    return rec


HARDEN = ("Add realistic traps to this case record WITHOUT making the correct policy decision ambiguous: e.g. a later "
          "correction of an earlier fact, a lower-precedence source that disagrees, an old expired record, a near-threshold "
          "value, a search that was thorough for one list but narrow for another. Keep it decidable under the policy. ")


def harden_job(llm, plat, dom, case, gold, cfg, t):
    pack = plat.pack(dom)
    rec = {"domain": dom, "case": case.id}
    try:
        sys = ("You make synthetic compliance cases harder for an AI analyst.\n\nPOLICY:\n" + _policy_text(pack) + "\n\n" + OUT_FMT)
        d = extract_json(llm.complete(sys, [{"role": "user", "content": f"CASE:\n{_case_text(case)}\n\nTASK: {HARDEN}"}]))
        if d.get("impossible"):
            rec.update(status="impossible"); return rec
        new = with_records(case, d)
        g2 = build_gold(new, pack)
        if g2 is None:
            rec.update(status="undecidable"); return rec
        _, agent, adapter = plat.build_agent(f"{dom}-claude")
        res = plat.run(dom, agent, new, adapter)
        first, final = res.attempts[0], res.attempts[-1]
        arg0 = plat._adapter(dom, adapter).to_argument(first.output, new)
        argN = plat._adapter(dom, adapter).to_argument(final.output, new)
        rec.update(status="ok", gold=g2.pratijna.value, decision=argN.pratijna.value,
                   first_verdict=first.trace.verdict, first_flagged=sorted(first.trace.fault_classes),
                   first_oracle=sorted(oracle(new, arg0, pack)), final_verdict=final.trace.verdict,
                   final_oracle=sorted(oracle(new, argN, pack)), rounds=len(res.attempts),
                   wrong_decision=argN.pratijna.value != g2.pratijna.value,
                   first_wrong=arg0.pratijna.value != g2.pratijna.value, usage=agent.llm.usage)
    except Exception as e:  # noqa: BLE001
        rec.update(status="invalid", error=f"{type(e).__name__}: {str(e)[:200]}")
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["perturb", "harden"]); ap.add_argument("--n", type=int, default=10)
    ap.add_argument("--model", default="claude-sonnet-5-5"); ap.add_argument("--seed", type=int, default=4242)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    cfg = yaml.safe_load(Path("configs/experiment.yaml").read_text())
    plat = Platform.from_config("configs/platform.yaml")
    t = datetime.fromisoformat(cfg["decision_time"]); rng = random.Random(a.seed)
    jobs = []
    for dom in ("screening", "aml", "fraud"):
        pack = plat.pack(dom)
        for cls in (list(TASKS) if a.mode == "perturb" else [None]):
            k = 0
            while k < a.n:
                case = get_world(dom)(rng, f"{a.mode}-{dom}-{cls}-{k}", plat.features, t, cfg["domains"][dom]["world"])
                gold = build_gold(case, pack)
                if gold is None or (cls == "anupalabdhi" and not gold.absence_claims):
                    continue
                jobs.append((dom, cls, case, gold)); k += 1

    def work(j):
        dom, cls, case, gold = j
        llm = ClaudeBackend(model=a.model, effort="low")
        return perturb_job(llm, plat, dom, cls, case, gold) if a.mode == "perturb" else \
            harden_job(llm, plat, dom, case, gold, cfg, t)
    with ThreadPoolExecutor(6) as ex:
        rows = list(ex.map(work, jobs))
    Path(a.out).write_text("\n".join(json.dumps(r, default=str) for r in rows))
    print(len(rows), "rows;", {s: sum(r["status"] == s for r in rows) for s in {r["status"] for r in rows}})


if __name__ == "__main__":
    main()
