"""The two things an integrator has to produce before an agent can be verified: the case, and what to tell the agent.

:func:`build_case` turns a record (who, what happened, which searches were made) into a case by computing the facts from
the feature catalogue. A fact whose inputs are not in the record is **left out and reported**, never filled in as False:
"no adverse media recorded" and "media was never looked at" are different things. :func:`contract` is the rule book the
agent argues from.
"""
from __future__ import annotations

from .core.context_facts import BLOCKS, CONTEXT_FACTS
from .core.model import Case, Entity
from .core.pack import DomainPack
from .features.store import FeatureStore

LISTED = "list_entry"       # entity kind of the other side of a comparison


def _inputs(transform: str, params: dict) -> list[str]:
    """The record fields a transform reads, as dotted paths. Identity comparisons answer None by themselves."""
    attr = params.get("attr")
    return {
        "in_list": [attr], "count_positive": [attr], "flag": [attr], "days_since": [attr],
        "near_threshold_count": ["transactions"], "pass_through_ratio": ["transactions"],
        "distinct_counterparties": ["transactions"],
        "activity_matches_profile": ["transactions", "declared_monthly_income"],
        "event_flag": [f"event.{attr}"], "event_value": [f"event.{attr}"],
        "new_device": ["known_devices", "event.device_id"], "payee_new": ["known_payees", "event.payee"],
        "amount_vs_avg_ratio": ["avg_payment", "event.amount"],
        "geo_velocity_kmh": ["last_login.ts", "last_login.geo", "event.ts", "event.geo"],
        "password_reset_within": ["last_password_reset", "event.ts"],
    }.get(transform, [])


def _missing(attributes: dict, paths: list[str]) -> list[str]:
    out = []
    for path in paths:
        node = attributes
        for part in path.split("."):
            node = node.get(part) if isinstance(node, dict) else None
            if node is None:             # null is what a system sends for "never looked": the same as absent
                out.append(path)
                break
    return out


def build_cases(record: dict, store: FeatureStore) -> list[tuple[Case, list[str]]]:
    """One case per listed entry. A screening hit is decided one pair at a time: facts are about the customer, so a case
    holding two entries mixes their names and dates, and the verifier then refuses to confirm or clear either."""
    entries = [e for e in record.get("entities", []) if e.get("kind") == LISTED]
    if len(entries) < 2:
        return [build_case(record, store)]
    if record.get("evidence"):
        raise ValueError("with several list entries the record cannot carry its own evidence: which entry is it about?")
    rest = [e for e in record["entities"] if e.get("kind") != LISTED]
    return [build_case({**record, "id": f"{record['id']}:{x['id']}", "entities": [*rest, x]}, store) for x in entries]


def build_case(record: dict, store: FeatureStore) -> tuple[Case, list[str]]:
    """(case with its facts, what was left out and why). `record` is a case without `evidence`: `id`, `domain`,
    `decision_time`, `entities` (the first, or `meta.subject`, is the one decided about; `list_entry` entities are what
    it is compared with), `searches`, `risk_tier`, `meta`. Evidence you already hold is kept and not recomputed."""
    case = Case.model_validate({**record, "evidence": record.get("evidence", [])})
    wanted = case.meta.get("subject")
    others = [e for e in case.entities if e.kind == LISTED]
    if len(others) > 1:
        raise ValueError(f"{len(others)} list entries: a case compares with one. Use build_cases (one case per entry)")
    own = [e for e in case.entities if e.kind != LISTED and (wanted is None or e.id == wanted)]
    if not own:
        raise ValueError("the record needs the entity being decided about (and meta.subject must name it)")
    subject: Entity = own[0]
    # a context fact is only ever computed here from its records: one supplied with the case is dropped
    held = [e for e in case.evidence if not set(e.facts) & set(CONTEXT_FACTS)]
    dropped = [f"supplied evidence {e.id}: context facts are computed from the records, not taken from the caller"
               for e in case.evidence if e not in held]
    case = case.model_copy(update={"evidence": held})
    have = {e.id for e in case.evidence}
    facts, skipped = [], dropped
    for f in store.features:
        if case.domain not in f.domains:
            continue
        if f.transform == "context_fact" and not any(subject.attributes.get(b) is not None for b in BLOCKS):
            continue                # an optional part of the record: nothing to report when none of it is there
        if f.pairwise and not others:
            if case.domain == "screening":
                skipped.append(f"{f.name}: no list_entry entity to compare with")
            continue
        if not f.pairwise and (lacks := _missing(subject.attributes, _inputs(f.transform, f.params))):
            skipped.append(f"{f.name}: the record has no {', '.join(lacks)}")
            continue
        for other in others if f.pairwise else [None]:
            # an equality over two records answers False when a side is empty, which would read as a mismatch
            if f.transform == "attr_equal" and (attr := f.params["attr"]) and any(
                    x.attributes.get(attr) in (None, "") for x in (subject, other)):
                skipped.append(f"{f.name}: {attr} is not recorded on both sides")
                continue
            try:
                made = store.materialise([f.name], subject=subject, counterpart=other, t=case.decision_time)
            except (KeyError, ValueError, TypeError) as e:
                skipped.append(f"{f.name}: a field could not be read ({type(e).__name__}: {e})")
                continue
            if not made:
                skipped.append(f"{f.name}: not determined by the record{f' against {other.id}' if other else ''}")
            facts += [x for x in made if x.id not in have]
    return case.model_copy(update={"evidence": [*case.evidence, *facts]}), skipped


def contract(pack: DomainPack, at=None) -> dict:
    """What the agent may argue from: the decisions, the rules (only those in force at `at`, if given) with every
    condition a reason must cover, and the searches needed before claiming something is absent."""
    rules = [r for r in pack.rules if at is None or r.in_force(at)]
    return {"domain": pack.name, "description": pack.description, "predicates": pack.predicates,
            "decisions": pack.decisions, "escalate_decision": pack.escalate_decision,
            "rules": [r.model_dump(mode="json", exclude_none=True) for r in rules],
            "absence_requirements": {k: v.model_dump(mode="json") for k, v in pack.absence_requirements.items()}}
