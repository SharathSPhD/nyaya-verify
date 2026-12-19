"""Run the finsynth agent-output benchmark through the platform. python experiments/finsynth/bench.py <release_dir> [out.md]"""
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import bridge as B  # noqa: E402
from nyaya_verify.core.pack import DomainPack  # noqa: E402
from nyaya_verify.core.verifier import Verifier, VerifierConfig  # noqa: E402

root = Path(sys.argv[1])
HERE = Path(__file__).parent
cfg = VerifierConfig.model_validate({"tier2_always": False})
res = {}
led = B.AmlLedger(root)
alerts = B.screening_alerts(root)
for dom, make_case, make_arg, pack in (
        ("aml", lambda r: B.aml_case(r, led), B.aml_argument, "aml.yaml"),
        ("screening", lambda r: B.screening_case(r, alerts), B.screening_argument, "screening.yaml")):
    v = Verifier(DomainPack.from_yaml(HERE / pack), cfg)
    rows = [json.loads(x) for x in (root / f"agent_outputs/{dom}_outputs.jsonl").open()]
    stats = defaultdict(lambda: {"n": 0, "flag": 0, "verdicts": Counter(), "classes": Counter(), "ex": None})
    for r in rows:
        key = r["fault_class"] or "(control)"
        case = make_case(r)
        arg = make_arg(r, case)
        tr = v.verify(case, arg)
        s = stats[key]
        s["n"] += 1
        s["flag"] += tr.verdict != "accept"
        s["verdicts"][tr.verdict] += 1
        s["classes"].update(tr.fault_classes)
        if s["ex"] is None and (tr.verdict == "accept") == (key != "(control)"):
            s["ex"] = {"output_id": r["output_id"], "verdict": tr.verdict,
                       "findings": [f.message[:140] for f in tr.findings][:2]}
    res[dom] = stats
L = ["# finsynth v0.1 through the Nyaya platform", "",
     "Recall = share of seeded faults not accepted. False alarm = share of controls not accepted.", ""]
for dom, stats in res.items():
    L += [f"## {dom}", "", "| class | n | flagged | rate | verdicts | detected as |", "|---|---|---|---|---|---|"]
    for k, s in sorted(stats.items(), key=lambda kv: (kv[0] != "(control)", kv[0])):
        L.append(f"| {k} | {s['n']} | {s['flag']} | {s['flag'] / s['n']:.1%} | {dict(s['verdicts'])} | "
                 f"{dict(s['classes'])} |")
    L.append("")
    misses = [(k, s["ex"]) for k, s in stats.items() if s["ex"] and k != "(control)"]
    if misses:
        L += ["Example misses (first accepted fault per class):", ""] + [f"- {k}: {e}" for k, e in misses] + [""]
    if stats["(control)"]["ex"]:
        L += [f"False-alarm example: {stats['(control)']['ex']}", ""]
out = "\n".join(L)
print(out)
if len(sys.argv) > 2:
    Path(sys.argv[2]).write_text(out)
