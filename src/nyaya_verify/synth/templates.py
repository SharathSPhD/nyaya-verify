"""Scenario templates: a whole fincrime scenario (attributes, rules, absence requirements) as data.

A template is authored independently of the verifier (by a person or an LLM that has not seen the
detectors). `to_pack` turns it into a DomainPack and `template_world` is a generic world sampler,
so any number of structurally different scenarios can be benchmarked without writing code.
The template, not the individual item, is the honest unit of independence (review B2).
"""
from __future__ import annotations

import random
import re
from datetime import datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, Field

from ..core.model import Case, Entity, Evidence, SearchRecord
from ..core.pack import AbsenceRequirement, DomainPack
from ..core.rules import Condition, Rule
from .faults import satisfying_value

DECISION_TIME = datetime(2026, 6, 1, 12, 0)


class AttrSpec(BaseModel):
    name: str
    type: Literal["bool", "int", "float", "enum"]
    min: float | None = None
    max: float | None = None
    values: list[str] | None = None
    pramana: Literal["pratyaksha", "anumana", "upamana", "shabda"] = "pratyaksha"
    source: str = "core_system"


class RuleSpec(BaseModel):
    id: str
    version: int = 1
    kind: Literal["vyapti", "indicator"]
    priority: int
    effective_from: str = "2020-01-01"
    effective_to: str | None = None
    conclusion: str                       # one of predicate.values
    conditions: list[dict]                # {attr, op, value}


class AbsenceSpec(BaseModel):
    attr: str                             # boolean attribute; False means "nothing found"
    sources: list[str]
    min_variants: int = 1
    window_days: int = 0


class PredicateSpec(BaseModel):
    name: str
    values: list[str]                     # [positive, negative]
    decisions: dict[str, str]
    escalate: str = "escalate"


class TemplateSpec(BaseModel):
    name: str
    theme: str = ""
    subject_kind: str = "entity"
    attributes: list[AttrSpec]
    predicate: PredicateSpec
    rules: list[RuleSpec]
    absence: list[AbsenceSpec] = Field(default_factory=list)

    def attr(self, name: str) -> AttrSpec | None:
        return next((a for a in self.attributes if a.name == name), None)


_WIN = re.compile(r"(?:^|_)(\d+)(d|day|days)(?:_|$)")
_UNIT = re.compile(r"(?:^|_)(usd|eur|gbp)(?:_|$)")


def infer_scope(name: str) -> dict:
    """Avacchedaka implied by an attribute's name: look-back window and currency."""
    out = {}
    if (m := _WIN.search(name)):
        out["window_days"] = int(m.group(1))
    if (m := _UNIT.search(name)):
        out["unit"] = m.group(1)
    return out


def to_pack(spec: TemplateSpec) -> DomainPack:
    pred = spec.predicate
    rules = [Rule(id=r.id, version=r.version, kind=r.kind, priority=r.priority,
                  effective_from=r.effective_from, effective_to=r.effective_to,
                  conclusion={"predicate": pred.name, "value": r.conclusion},
                  when={"all": [Condition(**c) for c in r.conditions]}) for r in spec.rules]
    return DomainPack(
        name=spec.name, description=spec.theme, predicates={pred.name: pred.values},
        decisions={pred.name: pred.decisions}, pramana_precedence=[
            "pratyaksha", "shabda", "anumana", "upamana"], escalate_decision=pred.escalate,
        attr_scopes={a.name: sc for a in spec.attributes if (sc := infer_scope(a.name))},
        absence_requirements={a.attr: AbsenceRequirement(
            sources=a.sources, min_variants=a.min_variants, window_days=a.window_days)
            for a in spec.absence}, rules=rules)


def validate(spec: TemplateSpec) -> list[str]:
    """Structural well-formedness, independent of any verifier behaviour."""
    bad = []
    names = [a.name for a in spec.attributes]
    if len(set(names)) != len(names):
        bad.append("duplicate attribute names")
    p = spec.predicate
    if len(p.values) != 2 or p.values[0] == p.values[1]:
        bad.append("predicate needs two distinct values")
    if set(p.decisions) != set(p.values) or len(set(p.decisions.values())) != 2 \
            or p.escalate in p.decisions.values():
        bad.append("decisions must map each value to a distinct decision, escalate distinct")
    for a in spec.attributes:
        if a.type in ("int", "float") and (a.min is None or a.max is None or a.min >= a.max):
            bad.append(f"{a.name}: numeric needs min<max")
        if a.type == "enum" and not (a.values and len(a.values) >= 2):
            bad.append(f"{a.name}: enum needs >=2 values")
    ids = set()
    for r in spec.rules:
        if (r.id, r.version) in ids:
            bad.append(f"duplicate rule {r.id} v{r.version}")
        ids.add((r.id, r.version))
        if r.conclusion not in p.values:
            bad.append(f"{r.id}: conclusion not a predicate value")
        if not r.conditions:
            bad.append(f"{r.id}: no conditions")
        seen = set()
        for c in r.conditions:
            a = spec.attr(c.get("attr"))
            op, v = c.get("op"), c.get("value")
            if a is None:
                bad.append(f"{r.id}: unknown attr {c.get('attr')}"); continue
            if c.get("attr") in seen:
                bad.append(f"{r.id}: attr repeated in one rule")
            seen.add(c.get("attr"))
            if op not in ("eq", "ne", "gt", "ge", "lt", "le", "in"):
                bad.append(f"{r.id}: bad op {op}")
            elif a.type in ("bool", "enum") and op not in ("eq", "in", "ne"):
                bad.append(f"{r.id}: ordering op on {a.type}")
            elif a.type == "bool" and not isinstance(v, bool):
                bad.append(f"{r.id}: bool attr needs true/false")
            elif a.type == "enum" and op == "in" and not (isinstance(v, list) and v):
                bad.append(f"{r.id}: 'in' needs a list")
            elif a.type == "enum" and op != "in" and v not in (a.values or []):
                bad.append(f"{r.id}: enum value not in values")
            elif a.type in ("int", "float") and (isinstance(v, bool) or not isinstance(v, (int, float))
                                                 or op == "in"):
                bad.append(f"{r.id}: numeric value needed")
        try:
            datetime.fromisoformat(r.effective_from)
            if r.effective_to:
                datetime.fromisoformat(r.effective_to)
        except ValueError:
            bad.append(f"{r.id}: bad date")
    for pos in p.values:
        if not any(r.kind == "vyapti" and r.conclusion == pos for r in spec.rules):
            bad.append(f"no vyapti concluding {pos}")
    if not any(r.kind == "indicator" for r in spec.rules):
        bad.append("needs an indicator")
    if not spec.absence:
        bad.append("needs an absence requirement")
    for a in spec.absence:
        at = spec.attr(a.attr)
        if at is None or at.type != "bool":
            bad.append(f"absence attr {a.attr} must be a bool attribute")
    return bad


# ----------------------------------------------------------------------- generic world
def _rand_value(a: AttrSpec, rng: random.Random, absence: set[str]):
    if a.type == "bool":
        return rng.random() < (0.15 if a.name in absence else 0.5)
    if a.type == "enum":
        return rng.choice(a.values)
    if a.type == "int":
        return rng.randint(int(a.min), int(a.max))
    return round(rng.uniform(a.min, a.max), 2)


def _sat(c: Condition, spec: TemplateSpec, rng: random.Random):
    a = spec.attr(c.attr)
    if c.op == "in":
        return rng.choice(c.value)
    if c.op == "ne" and a is not None and a.type in ("bool", "enum"):
        pool = [False, True] if a.type == "bool" else a.values
        pool = [v for v in pool if v != c.value]
        return rng.choice(pool) if pool else None
    return satisfying_value(c, rng)


def _assign(vals: dict, rule: Rule, rng: random.Random, spec: TemplateSpec) -> bool:
    new = {}
    for c in rule.when.all:
        if c.attr in vals:
            if not c.holds(vals[c.attr]):
                return False
            continue
        v = _sat(c, spec, rng)
        if v is None:
            return False
        new[c.attr] = v
    vals.update(new)
    return True


def template_world(spec: TemplateSpec, pack: DomainPack, force: Rule | None = None,
                   overrides: dict | None = None):
    """Return a world function (rng, case_id, fs, t, cfg) -> Case for this template."""
    absence = {a.attr for a in spec.absence}
    vyaptis = [r for r in pack.rules if r.kind == "vyapti"]

    def world(rng: random.Random, cid: str, fs, t: datetime, cfg: dict) -> Case:
        t = t or DECISION_TIME
        live = [r for r in vyaptis if r.in_force(t)]
        vals: dict[str, Any] = {}
        picks = [force] if force is not None else [rng.choice(live)]
        if force is None and rng.random() < 0.5:
            picks.append(rng.choice(live))
        if force is None and rng.random() < 0.15:
            picks.append(rng.choice(live))
        for r in picks:
            _assign(vals, r, rng, spec)
        for a in spec.attributes:
            vals.setdefault(a.name, _rand_value(a, rng, absence))
        vals.update(overrides or {})
        ev = []
        for i, a in enumerate(spec.attributes):
            ev.append(Evidence(id=f"E{i}", subject="S", pramana=a.pramana, source=a.source,
                               facts={a.name: vals[a.name]}, scope=infer_scope(a.name),
                               observed_at=t - timedelta(minutes=rng.randint(5, 3000))))
        searches = [SearchRecord(
            id=f"S-{a.attr}", pratiyogin=a.attr, subject="S", sources=list(a.sources),
            variants_checked=a.min_variants + rng.randint(0, 2),
            window_from=t - timedelta(days=a.window_days + rng.randint(0, 30)), window_to=t)
            for a in spec.absence]
        return Case(id=cid, domain=spec.name, decision_time=t,
                    entities=[Entity(id="S", kind=spec.subject_kind, attributes=vals)],
                    evidence=ev, searches=searches,
                    risk_tier="high" if rng.random() < 0.2 else "standard",
                    meta={"subject": "S", "predicate": spec.predicate.name,
                          "scenario": f"tpl:{spec.name}"})
    return world


def compose(specs: list[TemplateSpec], name: str) -> TemplateSpec:
    """Merge several templates into one larger policy (scale test).

    Attribute and rule names are prefixed per module; each module's two outcome values map onto the
    first module's, so the composite has one predicate. Priorities are kept, so the deciding rule
    must be found among many.
    """
    base = specs[0]
    pos, neg = base.predicate.values
    attrs, rules, absence = [], [], []
    for k, s in enumerate(specs):
        pre = f"m{k}_"
        m = {s.predicate.values[0]: pos, s.predicate.values[1]: neg}
        for a in s.attributes:
            attrs.append(a.model_copy(update={"name": pre + a.name}))
        for r in s.rules:
            rules.append(r.model_copy(update={
                "id": pre + r.id, "conclusion": m[r.conclusion],
                "conditions": [{**c, "attr": pre + c["attr"]} for c in r.conditions]}))
        for ab in s.absence:
            absence.append(ab.model_copy(update={"attr": pre + ab.attr}))
    return TemplateSpec(name=name, theme="composite", subject_kind=base.subject_kind,
                        attributes=attrs, predicate=base.predicate, rules=rules, absence=absence)
