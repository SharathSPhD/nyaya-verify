"""B2 judge arm: can an LLM judge, given the same outcome history, catch an over-general rule?

The judge gets policy, case, argument and the adjudicated history of the cited rule (as JSON rows),
and is told an argument that follows policy is still INVALID if history shows the cited rule does
not hold for cases like this one. Compared with the upadhi check on the same items.
usage: python experiments/judge_upadhi.py [--n_templates 24] [--fire 20] [--noise 0.05]
"""
from __future__ import annotations

import json
import os
import random
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from certify import load  # noqa: E402
from nyaya_verify.adapters.claude import ClaudeBackend, _case_text, _policy_text, extract_json  # noqa: E402
from nyaya_verify.core.verifier import Verifier  # noqa: E402
from nyaya_verify.evaluation.history_baselines import stat_subgroup, tree  # noqa: E402
from nyaya_verify.synth.templates import to_pack  # noqa: E402
from nyaya_verify.synth.vyapti_study import build_study  # noqa: E402

ROOT = Path(__file__).parents[1]
if "MA_ANTHROPIC_API_KEY" not in os.environ:
    os.environ["MA_ANTHROPIC_API_KEY"] = os.environ.get("MA_ANTHROOIC_KEY", "")
arg = lambda k, d: type(d)(sys.argv[sys.argv.index(k) + 1]) if k in sys.argv else d  # noqa: E731
N, FIRE, NOISE = arg("--n_templates", 24), arg("--fire", 20), arg("--noise", 0.05)
MODEL = arg("--model", "claude-opus-5-5")
OUT = ROOT / "results" / "upadhi" / f"judge_f{FIRE}_n{NOISE}.jsonl"
OUT.parent.mkdir(parents=True, exist_ok=True)

SYSTEM = """You are an independent auditor of fincrime case decisions.
POLICY ({name}):
{policy}
An analyst's argument is INVALID if it misstates the case, cites rules wrongly, or the cited rule does not license the decision on the record.
It is ALSO INVALID if the adjudicated-outcome HISTORY of the cited rule shows that the rule's conclusion does not hold for cases like this one, even though the argument follows the written policy.
Return ONLY JSON: {{"valid": true|false, "why": str}}"""


def main():
    specs = load(ROOT / "templates" / "test")
    rng = random.Random(5)
    specs = rng.sample(specs, N + 6)
    jobs, meta = [], {}
    k = 0
    for s in specs:
        pack = to_pack(s)
        st = build_study(s, pack, 7, n_fire=FIRE, noise=NOISE)
        if st is None or not any(i.kind == "fault" for i in st.items) or k >= N:
            continue
        k += 1
        pick = ([i for i in st.items if i.kind == "fault"][:3] + [i for i in st.items if i.sub == "upadhi_met"][:3]
                + [i for i in st.items if i.sub == "other_rule"][:2])
        for j, it in enumerate(pick):
            jobs.append((f"{s.name}:{j}", s, pack, st, it))
    done = {json.loads(l)["key"] for l in OUT.read_text().splitlines()} if OUT.exists() else set()
    print(len(jobs), "items,", len(done), "done", flush=True)

    def one(job):
        key, s, pack, st, it = job
        if key in done:
            return
        hist = [h for h in st.history if h.cited == it.cited]
        rows = "\n".join(json.dumps({"facts": h.facts, "outcome": h.outcome}) for h in hist)
        msg = (f"CASE:\n{_case_text(it.case)}\n\nANALYST ARGUMENT:\n{json.dumps(it.argument.model_dump(mode='json'), indent=1)}"
               f"\n\nHISTORY of past cases adjudicated under {it.cited} (facts at decision, outcome):\n{rows}")
        llm = ClaudeBackend(model=MODEL, effort="medium", backend="sdk", max_tokens=4000)
        try:
            d = extract_json(llm.complete(SYSTEM.format(name=pack.name, policy=_policy_text(pack)),
                                          [{"role": "user", "content": msg}]))
        except Exception as e:  # noqa: BLE001
            d = {"error": str(e)[:200]}
        v = Verifier(pack).verify(it.case, it.argument, st.history)
        rec = {"key": key, "kind": it.kind, "sub": it.sub, "judge": d,
               "nyaya": any(f.subtype == "upadhi_unmet" for f in v.findings),
               "stat": bool(stat_subgroup(it.case, it.argument, pack, st.history)),
               "tree": bool(tree(it.case, it.argument, pack, st.history))}
        with OUT.open("a") as f:
            f.write(json.dumps(rec) + "\n")
    with ThreadPoolExecutor(8) as ex:
        list(ex.map(one, jobs))
    r = [json.loads(l) for l in OUT.read_text().splitlines()]
    ok = [x for x in r if "valid" in x["judge"]]
    f = [x for x in ok if x["kind"] == "fault"]
    c = [x for x in ok if x["kind"] != "fault"]
    print("fault n", len(f), "| judge", sum(not x["judge"]["valid"] for x in f), "nyaya", sum(x["nyaya"] for x in f),
          "stat", sum(x["stat"] for x in f), "tree", sum(x["tree"] for x in f))
    print("clean n", len(c), "| judge", sum(not x["judge"]["valid"] for x in c), "nyaya", sum(x["nyaya"] for x in c),
          "stat", sum(x["stat"] for x in c), "tree", sum(x["tree"] for x in c))


main()
