"""Pack authoring: scaffold, lint, example-test, and compile-once from policy prose.

`lint_pack` finds the mistakes that would otherwise surface as false alarms in production:
non-binary predicates, decisions that do not cover a thesis value, rules concluding unknown values,
duplicate/overlapping versions, inverted validity windows, features missing from a catalogue.
`run_examples` replays recorded (case, argument, expected verdict/faults) so a pack change is
regression-tested like code. `compile_policy` turns policy prose into a draft pack ONCE through any
LLM callable (e.g. `claude -p`); the result is linted and then frozen as reviewable YAML (the LLM
is never in the verification path).
"""
from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

import yaml

from .core.model import Argument, Case
from .core.pack import DomainPack
from .core.verifier import Verifier, VerifierConfig

PRAMANA = {"pratyaksha", "anumana", "upamana", "shabda"}


@dataclass
class Issue:
    level: str   # error | warning
    code: str
    message: str

    def __str__(self):
        return f"{self.level.upper():7} {self.code}: {self.message}"


def lint_pack(pack: DomainPack, known_features: set[str] | None = None) -> list[Issue]:
    out: list[Issue] = []
    err = lambda c, m: out.append(Issue("error", c, m))
    warn = lambda c, m: out.append(Issue("warning", c, m))
    for pred, vals in pack.predicates.items():
        if len(vals) != 2:
            err("predicate-not-binary", f"{pred} must have exactly 2 values, has {vals}")
        for v in vals:
            if not pack.decision_for(pred, v):
                err("decision-missing", f"no decision mapped for {pred}={v}")
    for pred in pack.decisions:
        if pred not in pack.predicates:
            err("decision-unknown-predicate", f"decisions mention unknown predicate {pred}")
    if set(pack.pramana_precedence) != PRAMANA:
        err("pramana-precedence", f"must be a permutation of {sorted(PRAMANA)}")
    seen: dict[tuple, object] = {}
    by_id: dict[str, list] = {}
    for r in pack.rules:
        if (r.id, r.version) in seen:
            err("rule-duplicate", f"{r.id} v{r.version} defined twice")
        seen[(r.id, r.version)] = r
        by_id.setdefault(r.id, []).append(r)
        if r.conclusion.predicate not in pack.predicates:
            err("rule-unknown-predicate", f"{r.id} v{r.version} concludes unknown predicate "
                f"{r.conclusion.predicate}")
        elif r.conclusion.value not in pack.predicates[r.conclusion.predicate]:
            err("rule-unknown-value", f"{r.id} v{r.version} concludes {r.conclusion.value!r} not in "
                f"{pack.predicates[r.conclusion.predicate]}")
        if r.effective_to and r.effective_to < r.effective_from:
            err("window-inverted", f"{r.id} v{r.version} ends before it starts")
        if not r.when.all:
            err("rule-empty", f"{r.id} v{r.version} has no conditions")
        if known_features is not None:
            for a in r.condition_attrs() - known_features:
                err("feature-unknown", f"{r.id} v{r.version} uses {a!r} not in the feature catalogue")
    for rid, rs in by_id.items():
        rs.sort(key=lambda r: r.version)
        for a, b in pairwise(rs):
            if a.effective_to is None or a.effective_to >= b.effective_from:
                warn("versions-overlap", f"{rid} v{a.version} and v{b.version} are both in force on "
                     f"some date; set effective_to on v{a.version}")
        if [r.version for r in rs] != list(range(rs[0].version, rs[0].version + len(rs))):
            warn("versions-gap", f"{rid} versions are not consecutive: {[r.version for r in rs]}")
    for pred, vals in pack.predicates.items():
        for v in vals:
            if not any(r.kind == "vyapti" and r.conclusion.predicate == pred and r.conclusion.value == v
                       for r in pack.rules):
                warn("no-vyapti", f"no decisive (vyapti) rule concludes {pred}={v}; it can only be "
                     "reached by escalation")
    if not any(r.kind == "vyapti" for r in pack.rules):
        err("no-rules", "pack has no vyapti rules")
    for name, req in pack.absence_requirements.items():
        if req.min_variants < 1 or not req.sources:
            err("absence-config", f"absence requirement {name} needs sources and min_variants >= 1")
    return out


def has_errors(issues: list[Issue]) -> bool:
    return any(i.level == "error" for i in issues)


def run_examples(pack: DomainPack, examples: list[dict], config: dict | None = None) -> list[str]:
    """Each example: {name, case, argument, expect: {verdict, faults?: [..]}}. Returns failures."""
    v = Verifier(pack, VerifierConfig.model_validate({"unread_text": "pass", **(config or {})}))   # tests rules, acts on no text
    fails = []
    for ex in examples:
        tr = v.verify(Case.model_validate(ex["case"]), Argument.model_validate(ex["argument"]))
        exp = ex["expect"]
        if tr.verdict != exp["verdict"]:
            fails.append(f"{ex.get('name', '?')}: verdict {tr.verdict} != expected {exp['verdict']}")
        if "faults" in exp and set(exp["faults"]) != tr.fault_classes:
            fails.append(f"{ex.get('name', '?')}: faults {sorted(tr.fault_classes)} != "
                         f"{sorted(exp['faults'])}")
    return fails


def load_examples(path: str | Path) -> list[dict]:
    p = Path(path)
    return (json.loads(p.read_text()) if p.suffix == ".json"
            else yaml.safe_load(p.read_text())) or []


SCAFFOLD = """name: {name}
description: {description}
predicates: {{{pred}: [{pos}, {neg}]}}
decisions: {{{pred}: {{{pos}: escalate_for_review, {neg}: close}}}}
escalate_decision: escalate
pramana_precedence: [pratyaksha, shabda, anumana, upamana]
absence_requirements: {{}}
rules:
  - {{id: {up}-POS-1, version: 1, kind: vyapti, priority: 2, effective_from: 2020-01-01,
     conclusion: {{predicate: {pred}, value: {pos}}},
     when: {{all: [{{attr: risk_score, op: ge, value: 0.8}}]}}}}
  - {{id: {up}-NEG-1, version: 1, kind: vyapti, priority: 2, effective_from: 2020-01-01,
     conclusion: {{predicate: {pred}, value: {neg}}},
     when: {{all: [{{attr: risk_score, op: lt, value: 0.2}}]}}}}
"""


def scaffold_pack(name: str, predicate: str = "risk", pos: str = "high_risk",
                  neg: str = "low_risk", description: str = "") -> str:
    return SCAFFOLD.format(name=name, pred=predicate, pos=pos, neg=neg, up=name.upper(),
                           description=description or f"{name} decision policy")


COMPILE_PROMPT = """You convert a compliance policy into a machine-checkable rule pack. Output ONLY YAML.
Schema (same as the examples): name, description, predicates {{pred: [value_a, value_b]}} (exactly two
values), decisions {{pred: {{value: action}}}}, escalate_decision, pramana_precedence
[pratyaksha, shabda, anumana, upamana], absence_requirements {{name: {{sources, min_variants,
window_days}}}}, rules: list of {{id, version, kind: vyapti|indicator, priority (int, higher wins),
effective_from (YYYY-MM-DD), effective_to (optional), conclusion {{predicate, value}},
when {{all: [{{attr, op: eq|ne|gt|ge|lt|le|in, value}}]}}}}.
Use vyapti for decisive rules and indicator for red flags that are never decisive. Use snake_case
feature names. One rule per clause; keep policy thresholds exact; do not invent rules.
Pack name: {name}
POLICY:
{policy}
"""


def normalize_draft(d: dict) -> tuple[dict, list[Issue]]:
    """Repair the slips a model makes on messy policy text, and say so (never silently).
    Missing effective_from (policy gave only an end date) -> assumed 2000-01-01; version/priority
    strings -> int. Everything touched is reported as a warning for the human reviewer."""
    notes: list[Issue] = []
    for r in d.get("rules", []) if isinstance(d, dict) else []:
        rid = f"{r.get('id')} v{r.get('version')}"
        if not r.get("effective_from"):
            r["effective_from"] = "2000-01-01"
            notes.append(Issue("warning", "assumed-effective-from",
                               f"{rid}: policy gave no start date; assumed 2000-01-01, confirm"))
        for k in ("version", "priority"):
            if isinstance(r.get(k), str) and r[k].strip().isdigit():
                r[k] = int(r[k])
    notes += _renumber_versions(d)
    return d, notes


def _renumber_versions(d: dict) -> list[Issue]:
    """Policy revision labels ('1.1', 'B', 'v2') are not integers. Renumber such rule ids' versions 1..n by effective_from
    (order of appearance on ties) and warn, so the pack validates and history order follows the text's dates, not the label."""
    notes: list[Issue] = []
    groups: dict[str, list[dict]] = {}
    for r in d.get("rules", []) if isinstance(d, dict) else []:
        groups.setdefault(str(r.get("id")), []).append(r)
    for rid, rs in groups.items():
        if all(isinstance(x.get("version"), int) for x in rs):
            continue
        order = sorted(range(len(rs)), key=lambda i: (str(rs[i].get("effective_from") or ""), i))
        labels = [rs[i].get("version") for i in order]
        for n, i in enumerate(order, 1):
            rs[i]["version"] = n
        notes.append(Issue("warning", "renumbered-versions", f"{rid}: non-integer version labels {labels} renumbered 1..{len(rs)} by effective_from, confirm"))
    return notes


def similar_attrs(pack: DomainPack, cutoff: float = 0.8) -> list[Issue]:
    """Near-duplicate feature names (dob_diff_years vs dob_difference_years) are a classic compile slip
    that makes a rule silently never fire."""
    import difflib
    attrs = sorted({c.attr for r in pack.rules for c in r.when.all})
    out, seen = [], set()
    for i, a in enumerate(attrs):
        for b in attrs[i + 1:]:
            if difflib.SequenceMatcher(None, a, b).ratio() >= cutoff and (a, b) not in seen:
                seen.add((a, b))
                out.append(Issue("warning", "similar-attrs",
                                 f"{a!r} and {b!r} look like the same feature; unify the name"))
    return out


def compile_policy(policy_text: str, name: str, llm: Callable[[str], str]) -> tuple[DomainPack, list[Issue], str]:
    """One LLM call -> draft pack + lint issues + the raw YAML. Raises ValueError if unparseable."""
    raw = llm(COMPILE_PROMPT.format(name=name, policy=policy_text))
    m = re.search(r"```(?:ya?ml)?\s*\n(.*?)```", raw, re.DOTALL)
    text = m.group(1) if m else raw
    try:
        draft, notes = normalize_draft(yaml.safe_load(text))
        pack = DomainPack.model_validate(draft)
    except Exception as e:
        raise ValueError(f"compiled output is not a valid pack: {e}") from e
    try:
        from .narrative import case_reader
        named = case_reader.screen_texts(policy_text)       # the policy is a file someone handed over
    except ImportError:                                     # a tree without the screen (the public export)
        named = []
    if named is None:
        notes.append(Issue("warning", "steering-text", "the policy text was not screened for text that steers a check"))
    else:
        notes += [Issue("warning", "steering-text", f"the policy text tries to steer the check: {s!r}") for s in named]
    return pack, notes + lint_pack(pack) + similar_attrs(pack), text


def cli_llm(cmd: str = "claude -p", timeout: int = 300) -> Callable[[str], str]:
    """LLM callable that pipes the prompt to a signed-in CLI (subscription, no API key)."""
    def call(prompt: str) -> str:
        r = subprocess.run(cmd.split(), input=prompt, capture_output=True, text=True, timeout=timeout,
                           check=False)
        if r.returncode:
            raise RuntimeError(f"{cmd} failed (exit {r.returncode}): "
                               f"{(r.stderr or r.stdout).strip()[:300]}")
        return r.stdout
    return call
