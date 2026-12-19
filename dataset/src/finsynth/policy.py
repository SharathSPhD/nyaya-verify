"""Policy documents rendered deterministically from rule packs (templates), in three messy styles with distractor
clauses and amendment history. Gold = the rule pack the text must compile to. No LLM, no verifier code."""
from __future__ import annotations

import json
import random
import re
from pathlib import Path

OPS = {"eq": "is", "ne": "is anything other than", "ge": "is at least", "gt": "exceeds", "lt": "is below", "le": "does not exceed", "in": "is one of"}
DISTRACT = [
    "All staff must complete annual financial-crime awareness training and attest to it in the learning system.",
    "Records relating to this procedure are retained for the period required by applicable law and are held in the case management system.",
    "This procedure is reviewed at least annually by the second line of defence and whenever a regulatory change requires it.",
    "Nothing in this procedure limits the duty of any employee to report suspicion directly to the MLRO.",
    "Where this procedure conflicts with local law, local law prevails and the matter must be referred to Legal.",
    "Management information on alert volumes is reported monthly to the Financial Crime Committee.",
    "Tipping-off is prohibited: the customer must not be informed that a report has been or may be made.",
    "Exceptions require written approval from the Head of Financial Crime Compliance and are logged in the exceptions register.",
]


def _h(name: str) -> str:
    return name.replace("_", " ")


def _val(v) -> str:
    if isinstance(v, bool): return "true" if v else "false"
    if isinstance(v, list): return ", ".join(str(x) for x in v)
    return str(v)


def cond_text(c: dict, style: int) -> str:
    a, op, v = _h(c["attr"]), c["op"], c["value"]
    if op == "eq" and isinstance(v, bool):
        return f"{a} is confirmed" if v else f"{a} is not present"
    if style == 2:
        sym = {"eq": "=", "ne": "!=", "ge": ">=", "gt": ">", "lt": "<", "le": "<=", "in": "in"}[op]
        return f"{a} {sym} {_val(v)}" if op != "in" else f"{a} in [{_val(v)}]"
    return f"{a} {OPS[op]} {_val(v) if op != 'in' else '{' + _val(v) + '}'}"


def _rule_text(r: dict, style: int, rng: random.Random, pred: dict) -> str:
    conds = [cond_text(c, style) for c in r["conditions"]]
    joiner = ", and " if style == 1 else " AND "
    body = joiner.join(conds)
    concl = r["conclusion"].replace("_", " ")
    when = f" with effect from {r['effective_from']}" if r["effective_from"] else ""
    until = f"; withdrawn on {r['effective_to']}" if r["effective_to"] else ""
    kind = "A conclusive indicator" if r["kind"] == "vyapti" else "A supporting indicator only"
    if style == 0:
        return f"{r['id']} (v{r['version']}, precedence {r['priority']}){when}{until}. Where {body}, the alert shall be treated as: {concl}. [{kind}]"
    if style == 1:
        return f"Under rule {r['id']} (version {r['version']}){when}{until}, {kind.lower()} applies: if {body}, the outcome is {concl}; this carries precedence level {r['priority']}."
    return f"- [{r['priority']}] {body} => {concl} ({r['kind']}{', v' + str(r['version']) if r['version'] > 1 else ''}{when.replace(' with effect from', ', eff')}{until.replace('; withdrawn on', ', end')})"


def render(t: dict, seed: str) -> tuple[str, int]:
    rng = random.Random(seed)
    style = rng.randrange(3)
    pred = t["predicate"]
    rules = list(t["rules"])
    rng.shuffle(rules) if style != 2 else rules.sort(key=lambda r: -r["priority"])
    out = [f"# {t['theme']}" if style != 2 else f"PROCEDURE NOTE / {t['name'][:40]}"]
    out.append(f"Scope. This document governs the {pred['name'].replace('_', ' ')} decision for each {t['subject_kind'].replace('_', ' ')}. " + rng.choice(DISTRACT))
    out.append("Data used: " + "; ".join(f"{_h(a['name'])} ({a['type']}{', values ' + '/'.join(a['values']) if a.get('values') else ''}{', ' + str(a['min']) + '..' + str(a['max']) if a.get('min') is not None else ''}) from {a['source']}" for a in t["attributes"]) + ".")
    out.append("Decisions. " + " ".join(f"If the finding is {k.replace('_', ' ')}, action: {v.replace('_', ' ')}." for k, v in pred["decisions"].items()) + f" If rules of equal precedence disagree, {pred['escalate'].replace('_', ' ')}.")
    out.append("Rules." if style != 2 else "RULES (highest precedence first):")
    rt = [_rule_text(r, style, rng, pred) for r in rules]
    for i, x in enumerate(rt):
        out.append(x)
        if rng.random() < 0.35: out.append(rng.choice(DISTRACT))
    for ab in t.get("absence", []):
        out.append(f"Negative findings. A finding that {_h(ab['attr'])} is absent is valid only if at least {ab['min_variants']} name variants were searched in {', '.join(ab['sources'])} covering the last {ab['window_days']} days.")
    out.append("Where several rules apply, the rule with the highest precedence level governs; a rule withdrawn before the decision date, or not yet effective, is ignored.")
    out.append(rng.choice(DISTRACT))
    return "\n\n".join(out) + "\n", style


def build(templates_dir: Path, out: Path, splits=("dev", "test", "fresh")) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    idx, n = [], 0
    for split in splits:
        d = templates_dir / split
        if not d.is_dir(): continue
        (out / "policies" / split).mkdir(parents=True, exist_ok=True)
        for f in sorted(d.glob("*.json")):
            t = json.loads(f.read_text())
            text, style = render(t, f"{split}:{t['name']}")
            (out / "policies" / split / f"{t['name']}.txt").write_text(text)
            idx.append({"template": t["name"], "split": split, "style": ["numbered_clauses", "narrative_memo", "terse_bullets"][style], "doc": f"policies/{split}/{t['name']}.txt",
                        "gold": {"predicate": t["predicate"], "attributes": t["attributes"], "rules": t["rules"], "absence": t.get("absence", [])}})
            n += 1
    (out / "policies" / "index.jsonl").write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in idx))
    return {"policies": n}
