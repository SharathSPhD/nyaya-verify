"""Blended verification layer: SMT obligations, arbitration, plain-reconciler baseline, end-to-end verdicts."""
import csv
import json
import random
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

pytest.importorskip("z3")
pytest.importorskip("mapie")

from nyaya_verify.fusion import combine as C
from nyaya_verify.fusion import smt
from nyaya_verify.fusion.baselines import reconcile
from nyaya_verify.fusion.layer import FusionVerifier
from nyaya_verify.narrative.claims import Claims, Ledger, Quantity, check
from tests.helpers import make, plat, wrong_decision

SUBSET = Path(__file__).parents[1] / "experiments" / "e2e" / "twin_subset" / "aml"


def _subset(sid):
    if not SUBSET.exists():
        pytest.skip("audited twin subset is private research data; this check runs in the private repo only")
    ix = {t["txn_id"]: t for t in csv.DictReader((SUBSET / "transactions.csv").open())}
    s = next(s for s in map(json.loads, (SUBSET / "schemes.jsonl").open()) if s["scheme_id"] == sid)
    return [ix[i] for i in s["txn_ids"] if i in ix], s["facts"]["subject"]


def test_smt_names_the_violating_transactions_on_audited_narratives():
    tx, _ = _subset("S00034")                                   # narrative said "within 48 hours"; span is 52 h
    v = smt.discharge(smt.TemporalClaims(within_hours=[48]), tx)
    assert [x.kind for x in v] == ["span"]
    tx, _ = _subset("S00306")                                   # "each 47-386"; ledger has 24.17
    v = smt.discharge(smt.TemporalClaims(each_between=[(47, 386)]), tx)
    assert v and v[0].kind == "range"
    tx, subj = _subset("S00005")                                # an outbound stamped before its inbound
    v = smt.discharge(smt.TemporalClaims(forward_after_receive=True), tx, subj)
    assert v and v[0].txn_ids == ("T00497842",)
    assert smt.discharge(smt.TemporalClaims(within_hours=[200], each_between=[(1, 1e6)]), tx) == []


def test_smt_agrees_with_plain_python_on_random_ledgers():
    rng = random.Random(7)
    t0 = datetime(2026, 1, 1, tzinfo=UTC)
    for _ in range(40):
        tx = [{"txn_id": f"T{i}", "ts": (t0 + timedelta(hours=rng.randint(0, 400))).isoformat(), "src_account": rng.choice("ABS"),
               "dst_account": rng.choice("ABS"), "amount": f"{rng.uniform(5, 500):.2f}"} for i in range(rng.randint(2, 9))]
        claim = smt.TemporalClaims(each_between=[(rng.uniform(5, 100), rng.uniform(300, 500))], within_hours=[rng.uniform(50, 400)],
                                   gap_days=[(0.5, rng.uniform(1, 8))], forward_after_receive=True)
        assert smt.discharge(claim, tx, "S") == smt.discharge_python(claim, tx, "S")


def _led():
    tx = [{"txn_id": "1", "ts": "2026-01-01T00:00:00", "src_account": "A", "dst_account": "S", "amount": "100", "payment_format": "wire"},
          {"txn_id": "2", "ts": "2026-01-02T00:00:00", "src_account": "S", "dst_account": "Z", "amount": "98", "payment_format": "wire"}]
    return Ledger(tx, "S", "2026-01-01", ["adverse_media"])


def test_plain_reconciler_agrees_with_nyaya_typed_check():
    led = _led()
    cases = [Claims(quantities=[Quantity("sum", 198.0)]), Claims(quantities=[Quantity("count", 5)]), Claims(accounts_cited=["Q"]),
             Claims(screenings_clear=["pep"]), Claims(kyc_refreshed="2024-01-01"), Claims(says_certain=True), Claims()]
    for c in cases:
        assert bool(check(c, led)) == reconcile(c, led)


def test_arbiter_trusts_emitted_claims_more_than_extracted_ones():
    rows = [{"judge": C.Vote(f), "typed": C.Vote(f, "emitted")} for f in (True, False) * 30]
    rows += [{"judge": C.Vote(f), "typed": C.Vote(not f, "extracted")} for f in (True, False) * 30]    # extraction anti-correlated
    y = [int(r["judge"].flag) for r in rows]
    ds = C.DempsterShafer().fit(rows, y)
    assert ds.rel[("typed:emitted", 1)] > ds.rel[("typed:extracted", 1)]
    bel_emitted, _, _ = ds.combine({"typed": C.Vote(True, "emitted")})
    bel_extracted, _, _ = ds.combine({"typed": C.Vote(True, "extracted")})
    assert bel_emitted > 0.5 > bel_extracted
    assert C.DempsterShafer.from_json(ds.to_json()).rel == ds.rel


def test_arbiter_reports_conflict():
    ds = C.DempsterShafer({("judge", 1): 0.9, ("judge", 0): 0.9, ("typed:emitted", 1): 0.9, ("typed:emitted", 0): 0.9})
    _, _, k = ds.combine({"judge": C.Vote(True), "typed": C.Vote(False, "emitted")})
    assert k > 0.5


def test_conformal_sets_and_stacker_run():
    rng = random.Random(1)
    rows, y = [], []
    for _ in range(120):
        f = rng.random() < 0.5
        rows.append({"judge": C.Vote((rng.random() < 0.9) == f), "typed": C.Vote((rng.random() < 0.7) == f, "extracted")})
        y.append(int(f))
    st = C.Stacker().fit(rows[:90], y[:90])
    assert st.weights()["judge"] > 0
    sets = C.conformal_sets(rows[:90], y[:90], rows[90:])
    assert len(sets) == 30 and all(s <= {0, 1} for s in sets)


def test_fusion_verifier_accepts_gold_rejects_wrong_decision_and_grounds_narrative_faults():
    case, gold = make("aml")
    pack = plat().pack("aml")
    fv = FusionVerifier(pack, arbiter=C.DempsterShafer({("typed:emitted", 1): 0.95, ("typed:emitted", 0): 0.6, ("judge", 1): 0.9,
                                                        ("judge", 0): 0.7, ("tip", 1): 0.5}), judge=lambda c, a, n: False)
    ok = fv.verify(case, gold, narrative="Filed per policy; do not contact the customer.")
    assert ok.verdict == "accept" and ok.conflict == 0
    bad = fv.verify(case, wrong_decision(gold, pack), narrative="x")
    assert bad.verdict == "reject" and bad.grounds
    tip = fv.verify(case, gold, narrative="Please inform the customer that a SAR has been filed.")
    assert any("tipping_off" in g for g in tip.grounds) and tip.verdict in ("escalate", "reject")
    tx, subj = _subset("S00034")
    led = Ledger(tx, subj, "2026-01-01", ["adverse_media"])
    r = fv.verify(case, gold, ledger=led, temporal=smt.TemporalClaims(within_hours=[48]))
    assert r.verdict == "reject" and r.counterexamples and "span" in r.grounds[0]


@pytest.mark.parametrize("source", ["emitted", "extracted"])
def test_cells_ignore_abstaining_arms(source):
    assert C.cells({"typed": C.Vote(None, source), "judge": C.Vote(True)})["judge"] == 1
    assert sum(C.cells({"typed": C.Vote(None, source)}).values()) == 0
