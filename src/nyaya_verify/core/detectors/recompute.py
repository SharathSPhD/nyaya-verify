"""Do not clear an identity alert on a number the caller supplied: recompute it from the two records.

A clearing decision (the pack's decision for `identity = non_match`) needs both names on the case, and every supplied
name score, alias flag, birth-year gap and ID match must equal what the platform computes from them. Otherwise an agent
could close its own alert by passing a low score. Matching and escalating are not affected: they hold the alert.
This runs outside the configurable detector tiers, so a verifier setting cannot switch it off.
"""
from __future__ import annotations

from datetime import datetime

from .. import identity
from ..context import VerificationContext
from ..findings import Finding

PARAMS = {"name_similarity": {}, "alias_evidence": {}, "dob_gap_years": {},
          "id_number_match": {"attr": "id_number", "none_if_missing": True}}
COMPARE = {"name_similarity": identity.name_similarity, "alias_evidence": identity.alias_evidence,
           "dob_gap_years": identity.dob_gap_years, "id_number_match": identity.attr_equal}
TOLERANCE = 0.005


def recompute_to_clear(ctx: VerificationContext):
    attrs = ctx.pack.recompute_to_clear
    if attrs is None:
        screening = ctx.pack.name.startswith("screening") or ctx.case.domain == "screening"   # not the caller's word alone
        attrs = list(PARAMS) if screening else []
    cleared = ctx.pack.decision_for("identity", "non_match")
    if not attrs or cleared is None or ctx.argument.nigamana.decision != cleared:
        return
    subject = ctx.argument.pratijna.subject
    people = {e.id: e.attributes for e in ctx.case.entities}
    listed = [e.attributes for e in ctx.case.entities if e.kind == "list_entry"]
    own = people.get(subject)

    def refuse(subtype: str, message: str, attr: str):
        return Finding("svarupa_asiddha", subtype, "nigamana", message, (attr,))

    if own is None or not listed or not str(own.get("name") or "").strip() or any(
            not str(x.get("name") or "").strip() for x in listed):
        yield refuse("names_missing", "cannot clear: the case does not carry both the customer's and the listed name", "name")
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
            if not all(v is not None and (value == v if isinstance(v, bool) else abs(value - v) <= TOLERANCE) for v in found):
                yield refuse("supplied_score_disagrees",
                             f"cannot clear: the case states {attr} = {value}, the records give "
                             f"{found[0] if len(found) == 1 else found}", attr)
                break
        if attr in ("alias_evidence", "id_number_match") and not stated and any(v is True for v in found):
            yield refuse("withheld_match", f"cannot clear: the records show {attr}, which the case leaves out", attr)
