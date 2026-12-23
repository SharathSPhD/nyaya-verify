"""Typed narrative claims, checked against the case ledger (opt-in per argument).

No-op unless the argument carries `claims`. The ledger is `case.meta["ledger"]`:
{"transactions": [{ts, src_account, dst_account, amount, payment_format}], "subject": ..., "kyc_as_of": ...}.
Claims that cannot be checked because the case has no ledger are `unproven` (escalate), never silently passed.
"""
from __future__ import annotations

from ...narrative.claims import Claims, Ledger, Quantity, check, tipping_off
from ..context import VerificationContext
from ..findings import Finding
from ..limits import near_limit_band
from .base import register
from .reliance import reliance_findings

# claim-check kind -> (hetvabhasa, severity)
_MAP = {
    "quantity_mismatch": ("svarupa_asiddha", "fault"), "bound_violated": ("svarupa_asiddha", "fault"),
    "account_not_in_case": ("svarupa_asiddha", "fault"), "direction_wrong": ("svarupa_asiddha", "fault"),
    "kyc_date_wrong": ("svarupa_asiddha", "fault"), "unsupported_assertion": ("svarupa_asiddha", "fault"),
    "screening_not_performed": ("anupalabdhi", "fault"), "overclaimed_certainty": ("savyabhichara", "warning"),
}


def ledger_of(case) -> Ledger | None:
    raw = case.meta.get("ledger")
    if not raw or "transactions" not in raw:
        return None
    searches = [s.pratiyogin for s in case.searches]
    return Ledger(txns=list(raw["transactions"]), subject=raw.get("subject", ""),
                  kyc_as_of=raw.get("kyc_as_of", ""), searches=searches,
                  meta_attrs={{"sanctions": "sanctioned"}.get(x, x) for x in searches},
                  report_threshold=float(raw.get("report_threshold", 10000.0)),
                  near_limit_band=near_limit_band())


def to_claims(tc) -> Claims:
    """core.model.TypedClaims (agent-emitted) -> narrative.claims.Claims (checker input). One conversion, used by the detector and tests."""
    return Claims(
        quantities=[Quantity(q.quantity, q.value, q.scope, q.approx, q.bound, q.unit, q.window) for q in tc.quantities],
        accounts_cited=list(tc.accounts_cited), direction=[tuple(d) for d in tc.direction],
        entity_assertions=[tuple(e) for e in tc.entity_assertions], screenings_clear=list(tc.screenings_clear),
        kyc_refreshed=tc.kyc_refreshed, says_certain=tc.says_certain)


def from_claims(c: Claims):
    """narrative.claims.Claims (extractor output) -> core.model.TypedClaims (the argument field)."""
    from ..model import TypedClaims
    return TypedClaims.model_validate({
        "quantities": [{"quantity": q.quantity, "value": q.value, "scope": q.scope, "approx": q.approx, "bound": q.bound, "unit": q.unit, "window": q.window} for q in c.quantities],
        "accounts_cited": list(c.accounts_cited), "direction": [list(d) for d in c.direction],
        "entity_assertions": [list(e) for e in c.entity_assertions], "screenings_clear": list(c.screenings_clear),
        "kyc_refreshed": c.kyc_refreshed, "says_certain": c.says_certain})


@register
class TypedClaimsDetector:   # renamed from TypedClaims: core.model.TypedClaims is the data model, this is the check
    name = "typed_claims"

    def detect(self, ctx: VerificationContext):
        tc = ctx.argument.claims
        text = ctx.argument.narrative
        pack = ctx.pack
        sev_override = getattr(pack, "claim_severity", "warning")
        if tc is None and getattr(pack, "require_claims", False):
            yield Finding("unproven", "claims_required", "hetu",
                          "this pack requires typed claims alongside the argument; none were submitted", ())
        if tc is None:
            if text and pack.tipping_off_warning and tipping_off(text):
                yield Finding("viruddha", "tipping_off", "nigamana",
                              "the narrative advises informing the subject of a report or investigation", (),
                              severity=sev_override)
            return
        if pack.tipping_off_warning and tipping_off(text):
            yield Finding("viruddha", "tipping_off", "nigamana",
                          "the narrative advises informing the subject of a report or investigation", (),
                          severity=sev_override)
        yield from reliance_findings(ctx)
        if (tc.facts or tc.scores or tc.awaited) and not tc.model_dump(exclude={"facts", "scores", "awaited"}, exclude_defaults=True):
            return                                   # nothing here needs the ledger
        led = ledger_of(ctx.case)
        if led is None:
            yield Finding("unproven", "claims_without_ledger", "hetu",
                          "typed claims were submitted but the case has no meta.ledger to check them against", ())
            return
        c = to_claims(tc)
        for kind, detail in check(c, led):
            hv, sev = _MAP.get(kind, ("svarupa_asiddha", "fault"))
            sev = "warning" if sev_override == "warning" else sev
            yield Finding(hv, kind, "hetu", detail or kind, (), severity=sev)
