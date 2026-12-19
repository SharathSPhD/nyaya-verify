"""Opt-in policy: high-risk theses must rest on fresh RegTech evidence; default packs unchanged."""
from datetime import timedelta

from nyaya_verify.core.model import Evidence
from nyaya_verify.core.pack import RegtechConflict, RegtechPolicy
from nyaya_verify.core.verifier import Verifier
from nyaya_verify.regtech.pipeline import enrich_case
from tests.helpers import T, make, plat

POLICY = RegtechPolicy(
    required={"high": ["regtech.aml"]}, max_age_days=30,
    conflicts=[RegtechConflict(source="regtech.aml", fact="rt_aml_disposition", equals="alert",
                               predicate="suspicion", value="not_suspicious")])


def _ev(subject, disposition, age_days=0):
    return Evidence(id="RT-AML", subject=subject, pramana="anumana", source="regtech.aml",
                    facts={"rt_aml_disposition": disposition}, observed_at=T - timedelta(days=age_days))


def _setup(tier="high"):
    case, gold = make("aml", 3)
    case.risk_tier = tier
    pack = plat().pack("aml").model_copy(update={"regtech_evidence": POLICY})
    return case, gold, pack


def _subtypes(v):
    return {(f.hetvabhasa, f.subtype) for f in v.findings}


def test_default_pack_unchanged():
    case, gold = make("aml", 3)
    case.risk_tier = "high"
    assert not any(f.subtype.startswith("required_evidence") for f in plat()._verifiers["aml"].verify(case, gold).findings)


def test_missing_evidence_repairs_and_present_clears():
    case, gold, pack = _setup()
    v = Verifier(pack).verify(case, gold)
    assert ("svarupa_asiddha", "required_evidence_missing") in _subtypes(v)
    assert v.verdict in {"repair", "escalate", "reject"}
    ok = enrich_case(case, [_ev(gold.pratijna.subject, "review")])
    assert not any(f.subtype.startswith("required_evidence") for f in Verifier(pack).verify(ok, gold).findings)


def test_standard_tier_not_required():
    case, gold, pack = _setup("standard")
    assert not any(f.subtype.startswith("required_evidence") for f in Verifier(pack).verify(case, gold).findings)


def test_stale_evidence():
    case, gold, pack = _setup()
    old = enrich_case(case, [_ev(gold.pratijna.subject, "review", age_days=90)])
    assert ("kalatita", "required_evidence_stale") in _subtypes(Verifier(pack).verify(old, gold))


def test_conflict_escalates():
    case, gold, pack = _setup()
    g = gold.model_copy(deep=True)
    g.pratijna.predicate, g.pratijna.value = "suspicion", "not_suspicious"
    c = enrich_case(case, [_ev(g.pratijna.subject, "alert")])
    v = Verifier(pack).verify(c, g)
    assert ("satpratipaksha", "conflicts_with_regtech") in _subtypes(v)


def test_shipped_pack_validation():
    """aml_regtech = aml rules + evidence policy: no new false alarms once evidence is attached, and high-risk
    cases without it are sent back for repair; standard-tier cases are untouched."""
    from nyaya_verify.builtin import load_builtin
    base, shipped = Verifier(load_builtin("aml")), Verifier(load_builtin("aml_regtech"))
    n_missing = n_changed = n = 0
    for seed in range(1, 41):
        case, gold = make("aml", seed)
        ref = base.verify(case, gold).verdict
        std = shipped.verify(case, gold).verdict                         # standard tier by default
        assert std == ref or case.risk_tier != "standard"
        hi = case.model_copy(update={"risk_tier": "high"})
        n += 1
        v = shipped.verify(hi, gold)
        n_missing += any(f.subtype == "required_evidence_missing" for f in v.findings)
        ok = enrich_case(hi, [_ev(gold.pratijna.subject, "review")])
        w = shipped.verify(ok, gold)
        n_changed += w.verdict != base.verify(ok, gold).verdict
    assert n_missing == n and n_changed == 0
