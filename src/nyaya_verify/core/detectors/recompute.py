"""Do not clear an identity alert, or confirm one on a date, on a value the caller supplied: recompute it from the records.

A clearing decision (the pack's decision for `identity = non_match`) needs both names on the case, and every supplied
name score, alias flag, birth-year gap and ID match must equal what the platform computes from them. Otherwise an agent
could close its own alert by passing a low score. Where the pack confirms only on an exactly equal date of birth, a
confirmation is checked too: the records must show an equal full date or the same ID number, and what is stated about
them, the name and the aliases must agree. Escalating is not affected: it holds the alert.
This runs outside the configurable detector tiers, so a verifier setting cannot switch it off.
"""
from __future__ import annotations

from datetime import datetime

from .. import context_facts, identity
from ..context import VerificationContext
from ..findings import Finding

PARAMS = {"name_similarity": {}, "alias_evidence": {}, "dob_gap_years": {}, "dob_exact": {}, "dob_unconfirmed_same_year": {},
          "dob_conflict": {}, "dob_far_apart": {}, "id_number_other": {}, "id_number_conflict": {}, "nationality_match": {},
          "id_number_match": {"attr": "id_number", "same_kind": "id_type"}}
COMPARE = {"name_similarity": identity.name_similarity, "alias_evidence": identity.alias_evidence,
           "dob_gap_years": identity.dob_gap_years, "dob_exact": identity.dob_exact,
           "dob_unconfirmed_same_year": identity.dob_unconfirmed_same_year, "id_number_match": identity.attr_equal,
           "dob_conflict": identity.dob_conflict, "dob_far_apart": identity.dob_far_apart,
           "id_number_other": identity.id_number_other,
           "id_number_conflict": identity.id_number_conflict,
           "nationality_match": identity.nationality_equal}
TOLERANCE = 0.005


def _agrees(stated, computed) -> bool:
    """A value of another type (null, a number as text, 1 for true) disagrees; it must refuse, not raise."""
    if computed is None:
        return False
    if isinstance(computed, bool):
        return stated is computed
    return isinstance(stated, (int, float)) and not isinstance(stated, bool) and abs(stated - computed) <= TOLERANCE


def recompute_context_facts(ctx: VerificationContext):
    """A context fact stated on the case must be what the case's own records give; with no records it is unsupported.
    Escalating is not affected. Like the screening check below, no verifier setting switches this off."""
    if ctx.argument.nigamana.decision == ctx.pack.escalate_decision:
        return
    records = {e.id: e.attributes for e in ctx.case.entities}
    for e in ctx.case.evidence:
        for attr in e.facts.keys() & context_facts.CONTEXT_FACTS.keys():
            computed = context_facts.compute(attr, records.get(e.subject, {}), ctx.case.decision_time, e.subject)
            if not _agrees(e.facts[attr], computed):
                yield Finding("svarupa_asiddha", "supplied_fact_disagrees", "nigamana",
                              f"the case states {attr} = {e.facts[attr]}, the records give "
                              f"{'nothing' if computed is None else computed}", (attr, e.id))


def recompute_to_clear(ctx: VerificationContext):
    attrs = ctx.pack.recompute_to_clear
    if attrs is None:
        screening = ctx.pack.name.startswith("screening") or ctx.case.domain == "screening"   # not the caller's word alone
        attrs = list(PARAMS) if screening else []
    decision = ctx.argument.nigamana.decision
    cleared, matched = (ctx.pack.decision_for("identity", v) for v in ("non_match", "match"))
    confirming = matched is not None and decision == matched and any(
        r.conclusion.value == "match" and "dob_exact" in r.model_dump_json() for r in ctx.pack.rules)
    if confirming:
        attrs = [a for a in attrs if a in ("name_similarity", "alias_evidence", "dob_exact", "id_number_match")]
    if not attrs or not (confirming or (cleared is not None and decision == cleared)):
        return
    verb = "confirm" if confirming else "clear"
    subject = ctx.argument.pratijna.subject
    people = {e.id: e.attributes for e in ctx.case.entities}
    listed = [e.attributes for e in ctx.case.entities if e.kind == "list_entry"]
    own = people.get(subject)

    def refuse(subtype: str, message: str, attr: str):
        return Finding("svarupa_asiddha", subtype, "nigamana", message, (attr,))

    if own is None or not listed or not str(own.get("name") or "").strip() or any(
            not str(x.get("name") or "").strip() for x in listed):
        yield refuse("names_missing", f"cannot {verb}: the case does not carry both the customer's and the listed name", "name")
        return
    at: datetime = ctx.case.decision_time
    for attr in attrs:
        found = []
        for other in listed:
            try:
                found.append(COMPARE[attr](own, other, PARAMS[attr], at))
            except (KeyError, ValueError, TypeError):
                found.append(None)
        stated = [e.facts[attr] for e in ctx.case.evidence if e.subject == subject and attr in e.facts]
        for value in stated:
            if not all(_agrees(value, v) for v in found):
                yield refuse("supplied_score_disagrees",
                             f"cannot {verb}: the case states {attr} = {value}, the records give "
                             f"{found[0] if len(found) == 1 else found}", attr)
                break
        if not confirming and attr in ("alias_evidence", "id_number_match") and not stated and any(v is True for v in found):
            yield refuse("withheld_match", f"cannot clear: the records show {attr}, which the case leaves out", attr)
    if confirming and not any(identity.dob_exact(own, x, {}, at) is True
                              or identity.attr_equal(own, x, PARAMS["id_number_match"], at) is True for x in listed):
        yield refuse("confirmation_not_in_records",
                     "cannot confirm: the records show neither an equal full date of birth nor the same ID number", "dob")


def uncompared(case, subject: str | None = None, screening: bool = False) -> tuple[str, ...]:
    """Facts a screening list entry gives that the customer record cannot be compared with. A clearance on other facts
    would stand beside an identity check that was never made, whoever built the case. Every list entry counts, and the
    record is the one the decision is about (every customer record when no subject is named), so an added entity cannot
    hide the gap. "Comparable" is what ``identity.attr_equal`` says: a placeholder such as "N/A" is no number."""
    if case.domain != "screening" and not screening:
        return ()
    if subject is None:
        own = [e.attributes for e in case.entities if e.kind == "customer"] or [{}]
    else:
        own = [next((e.attributes for e in case.entities if e.id == subject), {})]
    listed = [e.attributes for e in case.entities if e.kind == "list_entry" and e.attributes.get("id_number")]
    how = PARAMS["id_number_match"]
    if any(identity._number(x["id_number"]) and identity.attr_equal(o, x, how, case.decision_time) is None
           for o in own for x in listed):
        return ("id_number",)
    return ()


def id_not_compared(ctx: VerificationContext) -> list[Finding]:
    """A screening clearance is held where the list entry gives an identity number that the customer record cannot be
    compared with: the gap is named, never read as a difference."""
    cleared = ctx.pack.decision_for("identity", "non_match")
    clears = ctx.thesis_value == "non_match" or cleared is not None and ctx.argument.nigamana.decision == cleared
    if ctx.escalates or not clears or not uncompared(ctx.case, ctx.argument.pratijna.subject,
                                                     ctx.pack.name.startswith("screening")):
        return []
    return [Finding("unproven", "required_fact_missing", "nigamana",
                    "cannot verify: the record has no id_number to compare", ("id_number",), severity="uncheckable")]
