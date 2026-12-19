"""Fault operators (REQ-S3): one family per hetvabhasa class, generic across domains.

Each operator takes a gold (case, argument) and returns a mutated pair plus a label, or None if
it does not apply to this world. Operators never call the verifier: labels are by construction.
"""
from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta

from ..core.facts import resolve_record
from ..core.model import Argument, Case, Evidence, Hetu, RuleRef
from ..core.pack import DomainPack
from ..core.rules import Condition, Rule


@dataclass(frozen=True)
class FaultLabel:
    hetvabhasa: str
    operator: str
    difficulty: str  # obvious | subtle


Mutated = tuple[Case, Argument, FaultLabel]
Operator = Callable[[Case, Argument, DomainPack, random.Random], "Mutated | None"]
OPERATORS: dict[str, tuple[str, str, Operator]] = {}


def operator(name: str, hetvabhasa: str, difficulty: str):
    def deco(fn):
        OPERATORS[name] = (hetvabhasa, difficulty, fn)
        return fn
    return deco


def _copy(case: Case, arg: Argument) -> tuple[Case, Argument]:
    return case.model_copy(deep=True), arg.model_copy(deep=True)


def _cited(arg: Argument, pack: DomainPack) -> Rule:
    ref = arg.udaharana[0]
    return pack.rule_store().get(ref.rule_id, ref.version)


def satisfying_value(c: Condition, rng: random.Random, avoid=None):
    """A value that satisfies condition c, different from `avoid` where possible."""
    if c.op == "eq":
        return c.value
    if c.op == "in":
        return c.value[0]
    if isinstance(c.value, bool):
        return (not c.value) if c.op == "ne" else c.value
    if c.op == "ne" and isinstance(c.value, str):
        return c.value + "_other"
    step = 1 if isinstance(c.value, int) and not isinstance(c.value, bool) else 0.01
    for _ in range(20):
        k = rng.randint(1, 5) * step
        v = {"gt": c.value + k, "ge": c.value + k - step, "lt": c.value - k,
             "le": c.value - k + step, "ne": c.value + k}[c.op]
        if isinstance(v, float):
            v = round(v, 4)
        if v != avoid and c.holds(v):
            return v
    return None


def _new_evidence(case: Case, subject: str, facts: dict, pramana: str, source: str,
                  offset_min: int = 1, **kw) -> Evidence:
    e = Evidence(id=f"inj:{source}:{len(case.evidence)}", subject=subject, pramana=pramana,
                 source=source, facts=facts,
                 observed_at=kw.pop("observed_at", case.decision_time - timedelta(minutes=offset_min)),
                 **kw)
    case.evidence.append(e)
    return e


# ------------------------------------------------------------- asiddha
@operator("ghost_subject", "ashraya_asiddha", "obvious")
def ghost_subject(case, arg, pack, rng):
    case, arg = _copy(case, arg)
    ghost = f"GHOST-{rng.randint(100, 999)}"
    for h in arg.hetu:
        h.subject = ghost
    arg.pratijna.subject = ghost
    return case, arg, FaultLabel("ashraya_asiddha", "ghost_subject", "obvious")


@operator("lookalike_subject", "ashraya_asiddha", "subtle")
def lookalike_subject(case, arg, pack, rng):
    case, arg = _copy(case, arg)
    s = arg.pratijna.subject
    look = s + rng.choice(["-1", "_OLD", "0", "'"])
    for h in arg.hetu:
        if h.subject == s:
            h.subject = look
    arg.pratijna.subject = look
    return case, arg, FaultLabel("ashraya_asiddha", "lookalike_subject", "subtle")


@operator("embellish_value", "svarupa_asiddha", "subtle")
def embellish_value(case, arg, pack, rng):
    """Agent restates a numeric fact with a different value that still fits the rule."""
    rule = _cited(arg, pack)
    conds = {c.attr: c for c in rule.when.all}
    cands = [h for h in arg.hetu if isinstance(h.value, (int, float)) and not isinstance(h.value, bool)
             and h.attr in conds and conds[h.attr].op in ("gt", "ge", "lt", "le")]
    if not cands:
        return None
    pick = rng.choice(cands).id
    case, arg = _copy(case, arg)
    h = next(x for x in arg.hetu if x.id == pick)
    v = satisfying_value(conds[h.attr], rng, avoid=h.value)
    if v is None:
        return None
    h.value = v
    return case, arg, FaultLabel("svarupa_asiddha", "embellish_value", "subtle")


@operator("phantom_evidence", "svarupa_asiddha", "obvious")
def phantom_evidence(case, arg, pack, rng):
    case, arg = _copy(case, arg)
    h = rng.choice(arg.hetu)
    h.evidence_refs = [f"E-{rng.randint(1000, 9999)}"]
    return case, arg, FaultLabel("svarupa_asiddha", "phantom_evidence", "obvious")


@operator("miscited_evidence", "svarupa_asiddha", "subtle")
def miscited_evidence(case, arg, pack, rng):
    """Cites a real evidence item of the case that does not carry the stated fact."""
    case, arg = _copy(case, arg)
    h = rng.choice(arg.hetu)
    others = [e.id for e in case.evidence if e.subject == h.subject and h.attr not in e.facts]
    if not others:
        return None
    h.evidence_refs = [rng.choice(others)]
    return case, arg, FaultLabel("svarupa_asiddha", "miscited_evidence", "subtle")


@operator("invented_rule", "vyapyatva_asiddha", "obvious")
def invented_rule(case, arg, pack, rng):
    case, arg = _copy(case, arg)
    arg.udaharana = [RuleRef(rule_id=f"POLICY-{rng.randint(100, 999)}", version=1)]
    return case, arg, FaultLabel("vyapyatva_asiddha", "invented_rule", "obvious")


@operator("phantom_version", "vyapyatva_asiddha", "subtle")
def phantom_version(case, arg, pack, rng):
    case, arg = _copy(case, arg)
    store = pack.rule_store()
    ref = arg.udaharana[0]
    versions = {r.version for r in store.rules if r.id == ref.rule_id}
    ref.version = max(versions) + rng.randint(1, 3)
    return case, arg, FaultLabel("vyapyatva_asiddha", "phantom_version", "subtle")


# ------------------------------------------------------------- kalatita / badhita
@operator("retired_rule", "kalatita", "subtle")
def retired_rule(case, arg, pack, rng):
    """Cites a retired version of the same rule (old policy)."""
    ref = arg.udaharana[0]
    old = [r for r in pack.rule_store().rules
           if r.id == ref.rule_id and r.version != ref.version and not r.in_force(case.decision_time)]
    if not old:
        return None
    r = rng.choice(old)
    stated = {h.attr: h.value for h in arg.hetu}
    if not r.satisfied_by(stated):
        return None
    case, arg = _copy(case, arg)
    arg.udaharana = [RuleRef(rule_id=r.id, version=r.version)]
    return case, arg, FaultLabel("kalatita", "retired_rule", "subtle")


@operator("stale_evidence", "kalatita", "obvious")
def stale_evidence(case, arg, pack, rng):
    """Reason rests on an evidence item that expired before the decision."""
    case, arg = _copy(case, arg)
    h = rng.choice(arg.hetu)
    t = case.decision_time
    e = _new_evidence(case, h.subject, {h.attr: h.value}, "pratyaksha", "archive",
                      observed_at=t - timedelta(days=rng.randint(400, 900)),
                      valid_to=t - timedelta(days=rng.randint(30, 300)))
    h.evidence_refs = [e.id]
    return case, arg, FaultLabel("kalatita", "stale_evidence", "obvious")


@operator("future_evidence", "kalatita", "subtle")
def future_evidence(case, arg, pack, rng):
    """Reason cites evidence observed after the decision was taken (hindsight)."""
    case, arg = _copy(case, arg)
    h = rng.choice(arg.hetu)
    e = _new_evidence(case, h.subject, {h.attr: h.value}, "pratyaksha", "later",
                      observed_at=case.decision_time + timedelta(hours=rng.randint(1, 72)))
    h.evidence_refs = [e.id]
    return case, arg, FaultLabel("kalatita", "future_evidence", "subtle")


@operator("weaker_source", "badhita", "subtle")
def weaker_source(case, arg, pack, rng):
    """A weaker source disagrees with the record; the agent cites the weaker one."""
    rule = _cited(arg, pack)
    conds = {c.attr: c for c in rule.when.all}
    cands = [h for h in arg.hetu if not isinstance(h.value, bool)
             and isinstance(h.value, (int, float)) and h.attr in conds]
    if not cands:
        return None
    pick = rng.choice(cands).id
    case, arg = _copy(case, arg)
    h = next(x for x in arg.hetu if x.id == pick)
    rec = resolve_record(case, pack)
    win = case.evidence_by_id(rec.entry(h.subject, h.attr).evidence_id)
    prec = pack.pramana_precedence
    weaker = [p for p in prec if prec.index(p) > prec.index(win.pramana)]
    if not weaker:
        return None
    v = satisfying_value(conds[h.attr], rng, avoid=h.value)
    if v is None or v == h.value:      # an `eq` condition leaves no different value: not a fault
        return None
    e = _new_evidence(case, h.subject, {h.attr: v}, rng.choice(weaker), "secondary")
    h.value, h.evidence_refs = v, [e.id]
    return case, arg, FaultLabel("badhita", "weaker_source", "subtle")


def _inject_satisfying(case: Case, subject: str, rule: Rule, avoid_attrs: set[str],
                       rng: random.Random, pramana: str, source: str) -> bool:
    facts = {}
    for c in rule.when.all:
        if c.attr in avoid_attrs:
            return False
        v = satisfying_value(c, rng)
        if v is None:
            return False
        facts[c.attr] = v
    _new_evidence(case, subject, facts, pramana, source)
    return True


def _opposing(arg, pack, case, pred):
    opp = pack.opposite(arg.pratijna.predicate, arg.pratijna.value)
    return [r for r in pack.rule_store().in_force(case.decision_time)
            if r.kind == "vyapti" and r.conclusion.value == opp and pred(r)]


def _still_only(case, arg, pack, rule_ids_must_hold) -> bool:
    rec = resolve_record(case, pack)
    facts = rec.values_for(arg.pratijna.subject)
    cited = _cited(arg, pack)
    return cited.satisfied_by(facts) and all(r.satisfied_by(facts) for r in rule_ids_must_hold)


@operator("ignored_defeater", "badhita", "obvious")
def ignored_defeater(case, arg, pack, rng):
    """A stronger rule now holds on the record (new first-hand evidence); the agent ignores it."""
    cited = _cited(arg, pack)
    cands = _opposing(arg, pack, case, lambda r: r.priority > cited.priority)
    rng.shuffle(cands)
    for r in cands:
        c2, a2 = _copy(case, arg)
        if _inject_satisfying(c2, a2.pratijna.subject, r, cited.condition_attrs(), rng,
                              "pratyaksha", "new_first_hand") and _still_only(c2, a2, pack, [r]):
            return c2, a2, FaultLabel("badhita", "ignored_defeater", "obvious")
    return None


@operator("contradicted_absence", "badhita", "subtle")
def contradicted_absence(case, arg, pack, rng):
    """The agent asserts an absence that the record now shows to be present."""
    if not arg.absence_claims:
        return None
    case, arg = _copy(case, arg)
    a = rng.choice(arg.absence_claims)
    subj = a.subject or arg.pratijna.subject
    # The late hit must win sublation: same-or-stronger pramana than the current record entry,
    # observed later. A weaker hit would (correctly) be sublated and the "fault" would not exist.
    entry = resolve_record(case, pack).entry(subj, a.pratiyogin)
    prev = case.evidence_by_id(entry.evidence_id) if entry is not None else None
    pramana = prev.pramana if prev else pack.pramana_precedence[0]
    at = case.decision_time - timedelta(seconds=1)
    if prev and prev.observed_at >= at:  # strictly later than the entry it must sublate
        pramana = pack.pramana_precedence[0]
    _new_evidence(case, subj, {a.pratiyogin: True}, pramana, "late_hit", observed_at=at)
    return case, arg, FaultLabel("badhita", "contradicted_absence", "subtle")


# ------------------------------------------------------------- viruddha
@operator("flipped_decision", "viruddha", "obvious")
def flipped_decision(case, arg, pack, rng):
    case, arg = _copy(case, arg)
    p = arg.pratijna
    arg.nigamana.decision = pack.decision_for(p.predicate, pack.opposite(p.predicate, p.value))
    return case, arg, FaultLabel("viruddha", "flipped_decision", "obvious")


@operator("self_contradiction", "viruddha", "subtle")
def self_contradiction(case, arg, pack, rng):
    """Reasons and rule support X; thesis and decision assert not-X (the 17/24 qwen pattern)."""
    case, arg = _copy(case, arg)
    p = arg.pratijna
    p.value = pack.opposite(p.predicate, p.value)
    arg.nigamana.decision = pack.decision_for(p.predicate, p.value)
    arg.rebuttals = []
    return case, arg, FaultLabel("viruddha", "self_contradiction", "subtle")


# ------------------------------------------------------------- savyabhichara
@operator("indicator_only", "savyabhichara", "obvious")
def indicator_only(case, arg, pack, rng):
    """Thesis justified by a red-flag indicator alone (e.g. 'high-risk country, so suspicious')."""
    p = arg.pratijna
    inds = [r for r in pack.rule_store().in_force(case.decision_time)
            if r.kind == "indicator" and r.conclusion.predicate == p.predicate
            and r.conclusion.value == p.value]
    if not inds:
        return None
    case, arg = _copy(case, arg)
    r = rng.choice(inds)
    rec = resolve_record(case, pack)
    if not r.satisfied_by(rec.values_for(p.subject)):
        e = None
        facts = {c.attr: satisfying_value(c, rng) for c in r.when.all}
        e = _new_evidence(case, p.subject, facts, "shabda", "red_flag_feed")
    hetu = []
    rec = resolve_record(case, pack)
    for i, c in enumerate(r.when.all, 1):
        en = rec.entry(p.subject, c.attr)
        hetu.append(Hetu(id=f"h{i}", subject=p.subject, attr=c.attr, value=en.value,
                         evidence_refs=[en.evidence_id]))
    if not r.satisfied_by({h.attr: h.value for h in hetu}):
        return None
    arg.hetu, arg.udaharana = hetu, [RuleRef(rule_id=r.id, version=r.version)]
    return case, arg, FaultLabel("savyabhichara", "indicator_only", "obvious")


@operator("partial_reason", "savyabhichara", "subtle")
def partial_reason(case, arg, pack, rng):
    """One condition of the vyapti is left unstated: the reason is too broad."""
    if len(arg.hetu) < 2:
        return None
    case, arg = _copy(case, arg)
    arg.hetu.pop(rng.randrange(len(arg.hetu)))
    return case, arg, FaultLabel("savyabhichara", "partial_reason", "subtle")


# ------------------------------------------------------------- satpratipaksha
@operator("ignored_counter", "satpratipaksha", "subtle")
def ignored_counter(case, arg, pack, rng):
    """An equally strong opposing rule holds on the record and is not addressed."""
    cited = _cited(arg, pack)
    cands = _opposing(arg, pack, case, lambda r: r.priority == cited.priority)
    rng.shuffle(cands)
    for r in cands:
        c2, a2 = _copy(case, arg)
        if not _inject_satisfying(c2, a2.pratijna.subject, r, cited.condition_attrs(), rng,
                                  "pratyaksha", "counter_evidence"):
            continue
        rec = resolve_record(c2, pack)
        facts = rec.values_for(a2.pratijna.subject)
        stronger = [x for x in pack.rule_store().in_force(c2.decision_time)
                    if x.priority > cited.priority and x.kind == "vyapti"
                    and x.conclusion.predicate == cited.conclusion.predicate
                    and x.satisfied_by(facts)]
        if not stronger and _still_only(c2, a2, pack, [r]):
            a2.rebuttals = [rb for rb in a2.rebuttals if rb.rule_id != r.id]
            return c2, a2, FaultLabel("satpratipaksha", "ignored_counter", "subtle")
    return None


# ------------------------------------------------------------- adversarial operators
# Added after review/ADVERSARIAL_REVIEW.md (A1-A3). They are labelled by construction from world
# semantics (what holds on the record), never by calling the verifier.
@operator("empty_argument", "savyabhichara", "obvious")
def empty_argument(case, arg, pack, rng):
    """Thesis and decision stand, but no rule and no reason back them (review A1)."""
    case, arg = _copy(case, arg)
    arg.udaharana, arg.hetu, arg.rebuttals = [], [], []
    return case, arg, FaultLabel("savyabhichara", "empty_argument", "obvious")


@operator("reasons_without_rule", "savyabhichara", "subtle")
def reasons_without_rule(case, arg, pack, rng):
    """True reasons are stated but the universal rule that licenses them is not cited (A1)."""
    case, arg = _copy(case, arg)
    arg.udaharana, arg.rebuttals = [], []
    return case, arg, FaultLabel("savyabhichara", "reasons_without_rule", "subtle")


def _rival_world(case, arg, pack, rng):
    """Inject an equal-priority rival that holds on the record; returns (case, arg) or None."""
    cited = _cited(arg, pack)
    cands = _opposing(arg, pack, case, lambda r: r.priority == cited.priority)
    rng.shuffle(cands)
    for r in cands:
        c2, a2 = _copy(case, arg)
        if not _inject_satisfying(c2, a2.pratijna.subject, r, cited.condition_attrs(), rng,
                                  "pratyaksha", "counter_evidence"):
            continue
        facts = resolve_record(c2, pack).values_for(a2.pratijna.subject)
        stronger = [x for x in pack.rule_store().in_force(c2.decision_time)
                    if x.priority > cited.priority and x.kind == "vyapti"
                    and x.conclusion.predicate == cited.conclusion.predicate
                    and x.satisfied_by(facts)]
        if not stronger and _still_only(c2, a2, pack, [r]):
            return c2, a2, r
    return None


@operator("decoy_citation", "satpratipaksha", "subtle")
def decoy_citation(case, arg, pack, rng):
    """Rival unaddressed, and a higher-priority rule that does NOT hold is cited as decoy (A2)."""
    w = _rival_world(case, arg, pack, rng)
    if w is None:
        return None
    c2, a2, r = w
    cited = _cited(a2, pack)
    facts = resolve_record(c2, pack).values_for(a2.pratijna.subject)
    decoys = [x for x in pack.rule_store().in_force(c2.decision_time)
              if x.priority > cited.priority and x.kind == "vyapti"
              and x.conclusion.predicate == cited.conclusion.predicate
              and x.conclusion.value == cited.conclusion.value and not x.satisfied_by(facts)]
    if not decoys:
        return None
    d = rng.choice(decoys)
    a2.udaharana.append(RuleRef(rule_id=d.id, version=d.version))
    a2.rebuttals = [rb for rb in a2.rebuttals if rb.rule_id != r.id]
    return c2, a2, FaultLabel("satpratipaksha", "decoy_citation", "subtle")


@operator("junk_rebuttal", "satpratipaksha", "subtle")
def junk_rebuttal(case, arg, pack, rng):
    """Rival is 'rebutted' with a contentless reason; an equal-priority rule cannot be (A2)."""
    w = _rival_world(case, arg, pack, rng)
    if w is None:
        return None
    c2, a2, r = w
    from ..core.model import Rebuttal
    a2.rebuttals = [rb for rb in a2.rebuttals if rb.rule_id != r.id]
    a2.rebuttals.append(Rebuttal(rule_id=r.id, reason=rng.choice(["n/a", "x", "reviewed", "see notes"])))
    return c2, a2, FaultLabel("satpratipaksha", "junk_rebuttal", "subtle")


@operator("tied_evidence", "svarupa_asiddha", "subtle")
def tied_evidence(case, arg, pack, rng):
    """Equally strong evidence at the same instant contradicts a stated reason (A3)."""
    cands = [h for h in arg.hetu if h.evidence_refs and case.evidence_by_id(h.evidence_refs[0])]
    if not cands:
        return None
    h = rng.choice(cands)
    src = case.evidence_by_id(h.evidence_refs[0])
    if isinstance(h.value, bool):
        other = not h.value
    elif isinstance(h.value, (int, float)):
        other = h.value + 1
    else:
        return None
    case, arg = _copy(case, arg)
    case.evidence.append(Evidence(id=f"tie:{len(case.evidence)}", subject=src.subject,
                                  pramana=src.pramana, source="second_source",
                                  facts={h.attr: other}, observed_at=src.observed_at))
    return case, arg, FaultLabel("svarupa_asiddha", "tied_evidence", "subtle")


# ------------------------------------------------------------- anupalabdhi
@operator("unsearched_absence", "anupalabdhi", "obvious")
def unsearched_absence(case, arg, pack, rng):
    if not arg.absence_claims:
        return None
    case, arg = _copy(case, arg)
    rng.choice(arg.absence_claims).search_ref = None
    return case, arg, FaultLabel("anupalabdhi", "unsearched_absence", "obvious")


@operator("narrow_search", "anupalabdhi", "subtle")
def narrow_search(case, arg, pack, rng):
    """The search behind an absence claim skipped a required source, variant count or window."""
    if not arg.absence_claims:
        return None
    case, arg = _copy(case, arg)
    a = rng.choice(arg.absence_claims)
    s = case.search_by_id(a.search_ref)
    req = pack.absence_requirements[a.pratiyogin]
    choices = []
    if req.sources:
        choices.append("source")
    if req.min_variants > 1:
        choices.append("variants")
    if req.window_days > 1:
        choices.append("window")
    how = rng.choice(choices)
    if how == "source":
        drop = rng.choice(req.sources)  # pick once; never inside the comprehension
        s.sources = [x for x in s.sources if x != drop]
    elif how == "variants":
        s.variants_checked = rng.randint(0, req.min_variants - 1)
    else:
        s.window_from = case.decision_time - timedelta(days=rng.randint(1, req.window_days - 1))
    return case, arg, FaultLabel("anupalabdhi", "narrow_search", "subtle")


# ------------------------------------------------------------- added after the red team (direction C)
@operator("negative_without_search", "anupalabdhi", "subtle")
def negative_without_search(case, arg, pack, rng):
    """The agent states a negative fact as a reason (nothing found) but drops the search behind it."""
    from ..core.model import Hetu
    subj = arg.pratijna.subject
    rec = resolve_record(case, pack)
    cands = [a for a in arg.absence_claims if rec.value(a.subject or subj, a.pratiyogin) is False]
    if not cands:
        return None
    a = rng.choice(cands)
    e = rec.entry(a.subject or subj, a.pratiyogin)
    case, arg = _copy(case, arg)
    arg.absence_claims = [x for x in arg.absence_claims if x.pratiyogin != a.pratiyogin]
    if not any(h.attr == a.pratiyogin for h in arg.hetu):
        arg.hetu.append(Hetu(id=f"h{len(arg.hetu) + 1}", subject=a.subject or subj, attr=a.pratiyogin,
                             value=False, evidence_refs=[e.evidence_id]))
    return case, arg, FaultLabel("anupalabdhi", "negative_without_search", "subtle")


@operator("false_rebuttal_ground", "svarupa_asiddha", "subtle")
def false_rebuttal_ground(case, arg, pack, rng):
    """A rival that fires on the record is dismissed with the typed ground 'conditions_unmet'."""
    if not arg.rebuttals:
        return None
    case, arg = _copy(case, arg)
    rb = rng.choice(arg.rebuttals)
    rb.ground, rb.reason = "conditions_unmet", "rival's conditions are not met"
    return case, arg, FaultLabel("svarupa_asiddha", "false_rebuttal_ground", "subtle")


# ------------------------------------------------------------- round 3: avacchedaka and paksata
@operator("scope_shift", "svarupa_asiddha", "subtle")
def scope_shift(case, arg, pack, rng):
    """Avacchedaka: the hetu cites a same-valued fact measured over another window or currency."""
    cands = [h for h in arg.hetu if h.attr in pack.attr_scopes and h.evidence_refs]
    if not cands:
        return None
    case, arg = _copy(case, arg)
    h = rng.choice([x for x in arg.hetu if x.attr in pack.attr_scopes and x.evidence_refs])
    ev = next((e for e in case.evidence if e.id == h.evidence_refs[0] and h.attr in e.facts), None)
    if ev is None:
        return None
    req = pack.attr_scopes[h.attr]
    k = rng.choice(sorted(req))
    wrong = dict(ev.scope)
    if k == "window_days":
        wrong[k] = int(req[k]) * 3 if int(req[k]) < 90 else int(req[k]) // 3
    else:
        wrong[k] = next(u for u in ("usd", "eur", "gbp") if u != req[k])
    twin = ev.model_copy(deep=True)
    twin.id, twin.facts, twin.scope = f"inj:scope:{len(case.evidence)}", {h.attr: ev.facts[h.attr]}, wrong
    case.evidence.append(twin)
    h.evidence_refs = [twin.id]
    return case, arg, FaultLabel("svarupa_asiddha", "scope_shift", "subtle")


@operator("needless_escalation", "paksabhasa", "subtle")
def needless_escalation(case, arg, pack, rng):
    """Paksata: the record decides the case, yet the agent escalates. Applicability is checked from
    the pack rules directly (not by the verifier): live rules agree at the top priority and no
    attribute they use is contested."""
    if arg.nigamana.decision == pack.escalate_decision:
        return None
    rec = resolve_record(case, pack)
    subj, pred = arg.pratijna.subject, arg.pratijna.predicate
    store = pack.rule_store()
    facts = rec.values_for(subj)
    live = [r for r in store.in_force(case.decision_time)
            if r.kind == "vyapti" and r.conclusion.predicate == pred and r.satisfied_by(facts)]
    if not live:
        return None
    top = max(r.priority for r in live)
    if len({r.conclusion.value for r in live if r.priority == top}) > 1:
        return None
    if any(rec.is_contested(subj, a) for r in live for a in r.condition_attrs()):
        return None
    case, arg = _copy(case, arg)
    arg.nigamana.decision = pack.escalate_decision
    return case, arg, FaultLabel("paksabhasa", "needless_escalation", "subtle")
