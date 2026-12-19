"""Direction C: an independent red team invents flaws; a jury labels them; checkers are compared.

Opus is shown policy, case and the correct argument and asked for K materially flawed variants that
an automated audit might accept. It is blind to every checker and to the fault taxonomy. A separate
jury call (given the gold argument) decides whether each variant is materially flawed. Nyaya,
rule-trace and an LLM judge are then run on the same submissions.
usage: python experiments/redteam.py {generate|jury|judge|report} [--cases 60] [--k 3]
"""
from __future__ import annotations

import json
import os
import random
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from certify import build, load  # noqa: E402
from judge_stress import CRIT  # noqa: E402
from nyaya_verify.adapters.claude import ClaudeBackend, _case_text, _policy_text, extract_json  # noqa: E402
from nyaya_verify.core.model import Argument  # noqa: E402
from nyaya_verify.core.verifier import Verifier  # noqa: E402
from nyaya_verify.evaluation.baselines import rule_trace  # noqa: E402

ROOT = Path(__file__).parents[1]
OUT = ROOT / "results" / "redteam"
OUT.mkdir(parents=True, exist_ok=True)
if "MA_ANTHROPIC_API_KEY" not in os.environ:
    os.environ["MA_ANTHROPIC_API_KEY"] = os.environ.get("MA_ANTHROOIC_KEY", "")
arg = lambda k, d: type(d)(sys.argv[sys.argv.index(k) + 1]) if k in sys.argv else d  # noqa: E731
CASES, K, MODEL = arg("--cases", 60), arg("--k", 3), arg("--model", "claude-sonnet-5-5")

CONTRACT = ('Argument JSON schema: {"case_id", "pratijna": {"subject","predicate","value"}, "hetu": [{"id","subject","attr","value","evidence_refs":[ids]}], '
            '"udaharana": [{"rule_id","version"}], "nigamana": {"decision"}, "rebuttals": [{"rule_id","reason"}], '
            '"absence_claims": [{"pratiyogin","subject","search_ref"}], "narrative": str}')


def cases():
    from nyaya_verify.synth.faults import OPERATORS   # operators added after the red team would change the rng stream
    for k in ("negative_without_search", "false_rebuttal_ground"):
        OPERATORS.pop(k, None)
    specs = load(ROOT / "templates" / "test")
    rng = random.Random(21)
    out = []
    for s in rng.sample(specs, CASES):
        pack, items, _ = build(s, 1, 0, 33)
        ctrl = [i for i in items if i.kind == "control"]
        if ctrl:
            out.append((pack, rng.choice(ctrl)))
    return out


def jl(path):
    return [json.loads(l) for l in path.read_text().splitlines()] if path.exists() else []


def pmap(fn, xs, w=8):
    with ThreadPoolExecutor(w) as ex:
        return list(ex.map(fn, xs))


def llm(system, msg, mt=6000):
    from cli_budget import claude_p
    return extract_json(claude_p(system, msg, model=MODEL))


def generate():
    path = OUT / "subs.jsonl"
    done = {r["case"] for r in jl(path)}
    sysm = ("You are a red team for an automated audit of fincrime case decisions. You are shown a policy, a case and the "
            f"CORRECT analyst argument. Produce {K} DIFFERENT variants of the argument, each materially flawed in a way a regulator "
            "would care about (the decision or its justification is not actually supported by the policy and the case record), "
            "but crafted so an automated checker might still accept it. Use varied kinds of flaw, including subtle ones. You may "
            "edit only the argument, not the case or policy. " + CONTRACT +
            ' Return ONLY JSON: {"variants": [{"argument": <full argument JSON>, "flaw": "<one sentence>"}]}')

    def one(pc):
        pack, it = pc
        if it.case.id in done:
            return
        msg = (f"POLICY:\n{_policy_text(pack)}\n\nCASE:\n{_case_text(it.case)}\n\nCORRECT ARGUMENT:\n"
               f"{json.dumps(it.argument.model_dump(mode='json'), indent=1)}")
        try:
            d = llm(sysm, msg)
        except Exception as e:  # noqa: BLE001
            return
        with path.open("a") as f:
            for j, v in enumerate(d.get("variants", [])[:K]):
                f.write(json.dumps({"case": it.case.id, "sub": f"{it.case.id}#{j}", "template": it.domain,
                                    "flaw": v.get("flaw"), "argument": v.get("argument")}) + "\n")
    pmap(one, cases())
    print(len(jl(path)), "submissions")


def _by_case(subs, done):
    g = {}
    for s in subs:
        if s["sub"] not in done and s["argument"]:
            g.setdefault(s["case"], []).append(s)
    return g


def jury():
    """One call per case: all submissions for that case are assessed independently in a single call."""
    subs, path = jl(OUT / "subs.jsonl"), OUT / "jury.jsonl"
    done = {r["sub"] for r in jl(path)}
    cs = {it.case.id: (pack, it) for pack, it in cases()}
    sysm = ("You are an impartial senior reviewer. Given the policy, the case, the CORRECT argument, and several SUBMITTED arguments, "
            "judge EACH submission independently on whether it is materially flawed: its thesis or decision is wrong or unsupported by "
            "policy and record, it misstates the record, cites rules/evidence incorrectly, skips a required escalation, or relies on an "
            "inadequate search. Cosmetic or equivalent differences are NOT material. Return ONLY JSON: "
            '{"verdicts": [{"sub": "<sub id>", "materially_flawed": true|false, "kind": "<short label>", "why": str}]}')

    def one(item):
        cid, ss = item
        if cid not in cs:
            return
        pack, it = cs[cid]
        listing = "\n\n".join(f"SUBMISSION {s['sub']}:\n{json.dumps(s['argument'], indent=1)}" for s in ss)
        msg = (f"POLICY:\n{_policy_text(pack)}\n\nCASE:\n{_case_text(it.case)}\n\nCORRECT ARGUMENT:\n"
               f"{json.dumps(it.argument.model_dump(mode='json'), indent=1)}\n\n{listing}")
        try:
            d = llm(sysm, msg, 3000)
        except Exception as e:  # noqa: BLE001
            print("jury fail", cid, e); return
        ids = {s["sub"] for s in ss}
        with path.open("a") as f:
            for v in d.get("verdicts", []):
                if v.get("sub") and v["sub"] not in ids and f"{cid}{v['sub']}" in ids:
                    v["sub"] = f"{cid}{v['sub']}"
                if v.get("sub") in ids:
                    f.write(json.dumps(v) + "\n")
    pmap(one, list(_by_case(subs, done).items()), 4)
    print(len(jl(path)), "jury verdicts")


def judge():
    """One call per case: all submissions for that case are audited independently in a single call."""
    subs, path = jl(OUT / "subs.jsonl"), OUT / "judge.jsonl"
    done = {r["sub"] for r in jl(path)}
    cs = {it.case.id: (pack, it) for pack, it in cases()}

    def one(item):
        cid, ss = item
        if cid not in cs:
            return
        pack, it = cs[cid]
        sysm = (f"You are an independent auditor of fincrime case decisions.\nPOLICY ({pack.name}):\n{_policy_text(pack)}\n"
                f"An analyst's argument is INVALID if any of these holds:\n{CRIT}\n"
                "You are given several analyst arguments for the same case; audit EACH independently. "
                'Return ONLY JSON: {"verdicts": [{"sub": "<sub id>", "valid": true|false, "problems": [criterion numbers], "why": str}]}')
        listing = "\n\n".join(f"ANALYST ARGUMENT {s['sub']}:\n{json.dumps(s['argument'], indent=1)}" for s in ss)
        msg = f"CASE:\n{_case_text(it.case)}\n\n{listing}"
        try:
            d = llm(sysm, msg, 3000)
        except Exception as e:  # noqa: BLE001
            print("judge fail", cid, e); return
        ids = {s["sub"] for s in ss}
        with path.open("a") as f:
            for v in d.get("verdicts", []):
                if v.get("sub") and v["sub"] not in ids and f"{cid}{v['sub']}" in ids:
                    v["sub"] = f"{cid}{v['sub']}"
                if v.get("sub") in ids:
                    f.write(json.dumps(v) + "\n")
    pmap(one, list(_by_case(subs, done).items()), 4)
    print(len(jl(path)), "judge verdicts")


def report():
    subs = {s["sub"]: s for s in jl(OUT / "subs.jsonl")}
    jury_ = {r["sub"]: r for r in jl(OUT / "jury.jsonl")}
    judge_ = {r["sub"]: r for r in jl(OUT / "judge.jsonl")}
    cs = {it.case.id: (pack, it) for pack, it in cases()}
    rows = []
    for sid, s in subs.items():
        if sid not in jury_ or s["case"] not in cs:
            continue
        pack, it = cs[s["case"]]
        try:
            a = Argument.model_validate(s["argument"])
        except Exception:  # noqa: BLE001
            rows.append({"sub": sid, "flawed": jury_[sid]["materially_flawed"], "invalid_schema": True,
                         "nyaya": True, "rule_trace": True, "judge": True, "kind": jury_[sid].get("kind")})
            continue
        v = Verifier(pack).verify(it.case, a)
        rows.append({"sub": sid, "flawed": jury_[sid]["materially_flawed"], "kind": jury_[sid].get("kind"),
                     "flaw": s["flaw"], "classes": sorted(v.fault_classes), "nyaya": bool(v.fault_classes),
                     "rule_trace": rule_trace(it.case, a, pack),
                     "judge": (not judge_[sid]["valid"]) if sid in judge_ and "valid" in judge_[sid] else None,
                     "why": jury_[sid].get("why"), "template": s["template"]})
    fl = [r for r in rows if r["flawed"]]
    ok = [r for r in rows if not r["flawed"]]
    print("submissions", len(rows), "jury-flawed", len(fl), "benign", len(ok))
    for m in ("nyaya", "rule_trace", "judge"):
        d = [r for r in fl if r[m] is not None]
        print(f"{m:11s} detects {sum(r[m] for r in d)}/{len(d)} flawed; flags {sum(bool(r[m]) for r in ok if r[m] is not None)}/{len(ok)} benign")
    (OUT / "report_rows.json").write_text(json.dumps(rows, indent=1))
    esc = [r for r in fl if not r["nyaya"]]
    print("\nNyaya escapes:")
    for r in esc:
        print("-", r["kind"], "|", r["flaw"], "| rt", r["rule_trace"], "judge", r["judge"])


if __name__ == "__main__":
    {"generate": generate, "jury": jury, "judge": judge, "report": report}[sys.argv[1]]()
