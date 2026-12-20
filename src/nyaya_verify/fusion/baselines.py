"""The plain baseline the review (issue 218) asked for: a claims-versus-ledger reconciler with no Nyaya machinery.
Deliberately independent of nyaya_verify.narrative.claims.check (own scopes, own tolerance): if the Nyaya typed layer adds nothing over this,
the evaluation must show it."""
from __future__ import annotations

from ..narrative.claims import Claims, Ledger


def reconcile(c: Claims, led: Ledger) -> bool:
    """True if any typed claim disagrees with the ledger."""
    amt = [float(t["amount"]) for t in led.txns]
    inn = [float(t["amount"]) for t in led.txns if t["dst_account"] == led.subject]
    out = [float(t["amount"]) for t in led.txns if t["src_account"] == led.subject]
    accts = {t["src_account"] for t in led.txns} | {t["dst_account"] for t in led.txns}
    for q in c.quantities:
        cand = {"count": [len(amt), len(inn), len(out)], "sum": [sum(amt), sum(inn), sum(out)], "max": [max(amt, default=0)],
                "avg": [sum(amt) / len(amt) if amt else 0]}.get(q.quantity)
        if cand is None or q.bound:
            continue
        tol = 0.08 if q.approx else 0.005
        if not any(abs(q.value - v) <= tol * max(1.0, abs(v)) for v in cand):
            return True
    if any(a not in accts for a in c.accounts_cited):
        return True
    if any(s not in led.searches for s in c.screenings_clear):
        return True
    return bool(c.kyc_refreshed and c.kyc_refreshed != led.kyc_as_of) or c.says_certain
