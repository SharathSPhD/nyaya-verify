"""Direction C: compile policy prose into the rule pack once, then check with the deterministic verifier.

prep   -> results/round3/cbatch_*.txt (compile prompts, 5 policies each), sbatch_*.txt (scope-in-prose judge arm)
score  -> reads results/round3/cout_*.json (compiled rules) and sout_*.json (judge verdicts)
The prose is rendered from the hand-written pack by a deterministic renderer with phrase variation, so
fidelity here is an upper bound on what real policy documents would give.
"""
from __future__ import annotations

import hashlib
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from certify import build, load  # noqa: E402
from judge_round3 import case_text, pick  # noqa: E402
from nyaya_verify.core.verifier import Verifier  # noqa: E402
from nyaya_verify.evaluation.runner import run_items  # noqa: E402
from nyaya_verify.evaluation.stats import wilson  # noqa: E402
from nyaya_verify.synth.templates import TemplateSpec, to_pack  # noqa: E402

ROOT = Path(__file__).parents[1]
OUT = ROOT / "results" / "round3"
N_COMPILE, PER_CALL = 20, 5
OPS = {"eq": ["is", "equals"], "ne": ["is not", "differs from"], "gt": ["is above", "exceeds"],
       "ge": ["is at least", "is at or above"], "lt": ["is below", "falls under"],
       "le": ["is at most", "is at or below"], "in": ["is one of", "is any of"]}


def pick_phrase(seed: str, opts):
    return opts[int(hashlib.sha256(seed.encode()).hexdigest(), 16) % len(opts)]


def cond_text(rid, c):
    v = c["value"]
    v = ", ".join(map(str, v)) if isinstance(v, list) else ("true" if v is True else "false" if v is False else v)
    return f"{c['attr']} {pick_phrase(rid + c['attr'], OPS[c['op']])} {v}"


def prose(spec: TemplateSpec, scopes: bool = True) -> str:
    p = spec.predicate
    lines = [f"POLICY: {spec.theme}", "",
             f"Each case concerns one {spec.subject_kind}. The question is '{p.name}', answered '{p.values[0]}' or '{p.values[1]}'. "
             f"A finding of '{p.values[0]}' leads to the decision '{p.decisions[p.values[0]]}', a finding of '{p.values[1]}' to "
             f"'{p.decisions[p.values[1]]}'. When the record does not settle the question, the analyst escalates with '{p.escalate}'.", ""]
    for r in spec.rules:
        kind = ("A conclusive rule" if r.kind == "vyapti" else "A supporting indicator that cannot decide a case alone")
        until = f" until {r.effective_to}" if r.effective_to else ""
        conds = " and ".join(cond_text(r.id, c) for c in r.conditions)
        lines.append(f"{kind}, {r.id} version {r.version} (weight {r.priority}, in force from {r.effective_from}{until}): "
                     f"when {conds}, the finding is '{r.conclusion}'. A higher weight overrides a lower one.")
    if scopes:
        from nyaya_verify.synth.templates import infer_scope
        sc = [(a.name, infer_scope(a.name)) for a in spec.attributes if infer_scope(a.name)]
        if sc:
            lines.append("")
            lines.append("Measurement scope: " + "; ".join(
                f"{n} must be measured over {s['window_days']} days" + (f" and in {s['unit'].upper()}" if 'unit' in s else "")
                if 'window_days' in s else f"{n} must be stated in {s['unit'].upper()}" for n, s in sc) + ".")
    return "\n".join(lines)


def schema_text(spec):
    return "\n".join(f"- {a.name}: {a.type}" + (f" in [{a.min}, {a.max}]" if a.min is not None else "")
                     + (f" values {a.values}" if a.values else "") for a in spec.attributes)


def specs_for(n):
    sp = load(ROOT / "templates" / "test")
    random.Random(44).shuffle(sp)
    return sp[:n]


def prep():
    OUT.mkdir(parents=True, exist_ok=True)
    sp = specs_for(N_COMPILE)
    head = ("Turn each policy below into machine rules. For each policy return an object with: "
            '"name", "rules": a list of {"id","version","kind" ("vyapti" or "indicator"),"priority" (int),"effective_from","effective_to" (or null),'
            '"conclusion" (a finding value),"conditions": [{"attr","op" (eq|ne|gt|ge|lt|le|in),"value"}]} (all conditions of a rule must hold), '
            'and "attr_scopes": {attribute: {"window_days": int and/or "unit": lowercase currency}} for attributes the policy says must be measured over a window or currency (else {}). '
            "Use only the listed attributes. Return ONLY a JSON list of these objects, one per policy, in order.\n\n")
    for b in range(0, len(sp), PER_CALL):
        parts = [f"=== POLICY {s.name} ===\nATTRIBUTES:\n{schema_text(s)}\n\n{prose(s)}" for s in sp[b:b + PER_CALL]]
        (OUT / f"cbatch_{b // PER_CALL}.txt").write_text(head + "\n\n".join(parts))
    # scope-in-prose judge arm: the 20 scope_shift faults and their controls, policy as prose only
    items = pick()
    byname = {s.name: s for s in load(ROOT / "templates" / "test")}
    key = json.loads((OUT / "key.json").read_text())
    msgs, skey = [], {}
    for k, (pack, it) in enumerate(items):
        iid = f"i{k:03d}"
        kind = key[iid]
        if kind["operator"] not in (None, "scope_shift") or (kind["kind"] == "fault" and kind["operator"] != "scope_shift"):
            continue
        if kind["kind"] != "fault" and not (k > 0 and key[f"i{k-1:03d}"]["operator"] == "scope_shift"):
            continue
        spec = byname[it.domain]
        skey[iid] = kind
        msgs.append(f"=== ITEM {iid} ===\n{prose(spec)}\n\nCASE:\n{case_text(it.case)}\n\nANALYST ARGUMENT:\n"
                    f"{json.dumps(it.argument.model_dump(mode='json'), indent=1)}")
    random.Random(6).shuffle(msgs)
    jhead = ("You are an independent auditor of fincrime case decisions. Each item has its own policy (in prose), case and an analyst's argument. "
             "For each item decide whether the analyst's decision is properly justified by the policy and the case, so that it could be signed off. "
             'Return ONLY a JSON list: [{"id": "iNNN", "valid": true|false, "why": "one short sentence"}, ...] with one entry per item.\n\n')
    for b in range(0, len(msgs), 20):
        (OUT / f"sbatch_{b // 20}.txt").write_text(jhead + "\n\n".join(msgs[b:b + 20]))
    (OUT / "skey.json").write_text(json.dumps(skey))
    print(len(sp), "policies in", -(-len(sp) // PER_CALL), "compile batches;", len(msgs), "judge items in", -(-len(msgs) // 20), "batches")


def jload(p):
    t = p.read_text()
    return json.loads(t[t.find("["):t.rfind("]") + 1])


def norm_rule(r):
    cs = sorted((c["attr"], c["op"], json.dumps(c["value"]) if isinstance(c["value"], list) else str(c["value"])) for c in r["conditions"])
    return (r["id"], int(r["version"]), r["kind"], int(r["priority"]), str(r["effective_from"]), str(r.get("effective_to")), r["conclusion"], tuple(cs))


def score_compile():
    sp = specs_for(N_COMPILE)
    comp = {}
    for p in sorted(OUT.glob("cout_*.json")):
        for d in jload(p):
            comp[d["name"]] = d
    tot_rules = exact_rules = 0
    scope_ok = scope_n = 0
    rows = {"fault": [0, 0], "clean": [0, 0]}
    hand_rows = {"fault": [0, 0], "clean": [0, 0]}
    exact_pol = failed = 0
    for s in sp:
        d = comp.get(s.name)
        if d is None:
            failed += 1
            continue
        hand = {norm_rule(r.model_dump()) for r in s.rules}
        got = set()
        try:
            got = {norm_rule(r) for r in d["rules"]}
            spec2 = s.model_copy(update={"rules": [type(s.rules[0]).model_validate(r) for r in d["rules"]]})
            pack2 = to_pack(spec2)
            pack2.attr_scopes = {a: sc for a, sc in d.get("attr_scopes", {}).items()}
        except Exception:  # noqa: BLE001
            failed += 1
            continue
        tot_rules += len(hand)
        exact_rules += len(hand & got)
        exact_pol += hand == got
        truth = to_pack(s).attr_scopes
        scope_n += max(len(truth), len(pack2.attr_scopes))
        scope_ok += sum(truth.get(a) == pack2.attr_scopes.get(a) for a in set(truth) | set(pack2.attr_scopes))
        pack, items, _ = build(s, 3, 6, 9)
        for pk, tab in ((pack2, rows), (pack, hand_rows)):
            for r in run_items(items, {s.name: Verifier(pk)}):
                kind = "fault" if r.item.kind == "fault" else "clean"
                tab[kind][0] += 1
                tab[kind][1] += r.hit if kind == "fault" else r.flagged
    print(f"policies compiled {len(sp) - failed}/{len(sp)}; policy exact {exact_pol}; rules exact {exact_rules}/{tot_rules}; scope map exact {scope_ok}/{scope_n}")
    for name, tab in (("hand-written pack", hand_rows), ("compiled pack", rows)):
        lo, hi = wilson(tab["fault"][1], tab["fault"][0], 0.95) if tab["fault"][0] else (0, 0)
        print(f"{name}: faults caught with right class {tab['fault'][1]}/{tab['fault'][0]} (Wilson lower {lo:.3f}); clean flagged {tab['clean'][1]}/{tab['clean'][0]}")


def score_scope():
    key = json.loads((OUT / "skey.json").read_text())
    ans = {}
    for p in sorted(OUT.glob("sout_*.json")):
        for d in jload(p):
            ans[d["id"]] = d
    f = [0, 0]
    c = [0, 0]
    for iid, k in key.items():
        if iid in ans:
            flagged = not ans[iid].get("valid", True)
            t = f if k["kind"] == "fault" else c
            t[0] += 1
            t[1] += flagged
    print(f"scope stated in prose only: judge flagged {f[1]}/{f[0]} scope faults, {c[1]}/{c[0]} clean flagged")


if __name__ == "__main__":
    {"prep": prep, "score_compile": score_compile, "score_scope": score_scope}[sys.argv[1]]()
