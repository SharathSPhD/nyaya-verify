"""How often each rule of a pack that can decide a case alone fires, and how often it agrees with what was decided
(`nyaya rule-audit`, docs/INTEGRATE.md). Runs in this process only: it reads cases, opens no connection, writes no audit
record and never changes the pack. The report holds counts, not case contents.
"""
from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterable
from pathlib import Path

from .core.facts import resolve_record
from .core.model import Case
from .core.pack import DomainPack
from .core.verifier import Verifier, VerifierConfig
from .evaluation.stats import wilson
from .intake import build_cases
from .synth.gold import build_gold

MIN_CASES = 30      # fewer decisions than this and a rule's accuracy is not judged


def _rate(k: int, n: int) -> list[float] | None:
    return [round(k / n, 4), *(round(x, 4) for x in wilson(k, n))] if n else None


def releases(pack: DomainPack, predicate: str, value: str) -> bool:
    """Packs list the value that acts first and the one that lets the case go second."""
    return pack.predicates.get(predicate, [None])[1:] == [value]


def observe(case: Case, pack: DomainPack, verifier: Verifier) -> dict:
    """What each deciding rule in force made of one case. Holds rule ids and fact names, no values."""
    subject, predicate = case.meta["subject"], case.meta["predicate"]
    facts = resolve_record(case, pack).values_for(subject)
    seen = []
    for r in pack.rule_store().in_force(case.decision_time):
        if r.kind != "vyapti" or r.id in pack.hold_only or r.conclusion.predicate != predicate:
            continue
        missing = sorted(a for a in r.condition_attrs() if facts.get(a) is None)
        met = r.satisfied_by(facts)
        # unsure: nothing known rules it out, and something it needs is missing
        unsure = not met and bool(missing) and all(c.holds(facts.get(c.attr)) for c in r.when.all if c.attr not in missing)
        seen.append([r.id, r.version, met, unsure, missing])
    gold = build_gold(case, pack)
    decided = None
    if gold and verifier.verify(case, gold).verdict == "accept":        # decided means accepted
        decided = [gold.udaharana[0].rule_id, gold.udaharana[0].version, gold.pratijna.value]
    return {"rules": seen, "decided": decided}


def summarise(pack: DomainPack, observed: Iterable[tuple[dict, str | None]]) -> dict:
    """`observed` are (`observe` result, the thesis value decided in the past, or None without a final decision)."""
    total = decided = 0
    past = Counter()                                    # past value -> cases
    met, fired, judged_fires, agreed, unsure = Counter(), Counter(), Counter(), Counter(), Counter()
    cases_of, unknown = Counter(), Counter()            # rule -> cases it was in force for; (rule, fact) -> unknown
    rules = {(r.id, r.version): r for r in pack.rules if r.kind == "vyapti" and r.id not in pack.hold_only}
    for seen, value in observed:
        total += 1
        past[value] += 1
        for rule, version, was_met, was_unsure, missing in seen["rules"]:
            key = (rule, version)
            cases_of[key] += 1
            met[key] += was_met
            unsure[key] += was_unsure
            unknown.update((key, a) for a in missing)
        if seen["decided"]:
            rule, version, thesis = seen["decided"]
            key = (rule, version)
            decided += 1
            fired[key] += 1
            if value is not None:
                judged_fires[key] += 1
                agreed[key] += value == thesis
    out = []
    for key, r in sorted(rules.items()):                # every deciding rule is listed, also one no case reached
        predicate, value = r.conclusion.predicate, r.conclusion.value
        n, k = judged_fires[key], agreed[key]
        rel = releases(pack, predicate, value)
        acted_past = sum(c for v, c in past.items() if v is not None and not releases(pack, predicate, v))
        out.append({"rule": r.id, "version": r.version, "value": value, "effect": "releases" if rel else "acts",
                    "cases": cases_of[key], "conditions_met": met[key], "fires": fired[key], "fires_with_outcome": n,
                    "agreed": k, "precision": _rate(k, n),
                    # of the past cases that were acted on, the share this rule would have let go
                    "released_against_past": _rate(n - k, acted_past) if rel and n else None,
                    "could_not_tell": unsure[key],
                    "unknown_facts": {a: round(unknown[key, a] / cases_of[key], 4)
                                      for a in sorted(r.condition_attrs()) if cases_of[key]},
                    "judged": n >= MIN_CASES})
    return {"pack": pack.name, "cases": total, "with_outcome": total - past[None], "decided_by_a_rule": decided,
            "min_cases_to_judge": MIN_CASES, "rules": out}


def audit(pack: DomainPack, rows: Iterable[tuple[Case, str | None]]) -> dict:
    """`rows` are (case, the thesis value decided in the past, or None if there was no final decision)."""
    verifier = Verifier(pack, VerifierConfig(unread_text="pass"))     # audits the typed rules; acts on no text
    return summarise(pack, ((observe(case, pack, verifier), value) for case, value in rows))


def to_case(record: dict, pack: DomainPack, store) -> Case:
    """A built case (it carries evidence) as it is, or a record whose facts are computed, as `nyaya case` does."""
    meta = dict(record.get("meta") or {})
    if len(pack.predicates) == 1:
        meta.setdefault("predicate", next(iter(pack.predicates)))
    meta.setdefault("subject", record["entities"][0]["id"])
    record = {**record, "meta": meta}
    if record.get("evidence"):
        case = Case.model_validate(record)
    else:
        built = build_cases(record, store)
        if len(built) > 1:
            raise ValueError("one case per list entry: a decision is about one pair")
        case = built[0][0]
    if not case.meta.get("predicate"):
        raise ValueError("meta.predicate is missing")
    return case


def read_cases(path: str | Path, pack: DomainPack, store) -> tuple[list[tuple[Case, str | None]], list[dict]]:
    """JSON lines, each `{"case": <case or record>, "decision": <what you decided>}`. A case without `evidence` is a
    record and its facts are computed, as `nyaya case` does. `decision` is one of the pack's decisions; its escalation
    decision, or null, means no final outcome. A line that cannot be used is left out and reported by number."""
    values = {d: v for by in pack.decisions.values() for v, d in by.items()}
    rows, skipped = [], []
    with Path(path).open(encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            if not line.strip():
                continue
            try:
                item = json.loads(line)
                record, decision = item["case"], item["decision"]
                if decision is not None and decision != pack.escalate_decision and decision not in values:
                    raise ValueError(f"decision is not one of {sorted(values)}, {pack.escalate_decision!r} or null")
                case = to_case(record, pack, store)
                rows.append((case, values.get(decision)))
            except (ValueError, KeyError, TypeError, IndexError, AttributeError) as e:
                skipped.append({"line": n, "why": f"{type(e).__name__}: {str(e).splitlines()[0][:200] if str(e) else ''}"})
    return rows, skipped


def table(report: dict) -> str:
    def pct(r):
        return "-" if not r else f"{r[0]:.0%} ({r[1]:.0%}-{r[2]:.0%})"
    lines = [f"{report['cases']} cases, {report['with_outcome']} with a past outcome, "
             f"{report['decided_by_a_rule']} decided by a rule",
             f"{'rule':24} {'effect':8} {'cases':>6} {'fires':>6}  {'agreed with you (95%)':22} {'could not tell':>14}  facts unknown"]
    for r in report["rules"]:
        gaps = ", ".join(f"{a} {s:.0%}" for a, s in r["unknown_facts"].items() if s) or "-"
        right = pct(r["precision"]) if r["judged"] else f"too few ({r['fires_with_outcome']})"
        name = f"{r['rule']} v{r['version']}"
        lines.append(f"{name:24} {r['effect']:8} {r['cases']:>6} {r['fires']:>6}  {right:22} {r['could_not_tell']:>14}  {gaps}")
    lines.append("cases: how many the rule was in force for. could not tell: a missing fact left it neither met nor ruled out.")
    lines.append("Agreement is with your past decisions, which can themselves be wrong. "
                 f"A rule with under {report['min_cases_to_judge']} decisions is not judged.")
    return "\n".join(lines)
