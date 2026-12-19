"""finsynth dataset connector: cases for all three domains, mapped agent outputs, honest scoring."""
from pathlib import Path

import pytest

from nyaya_verify.connectors.benchmark import evaluate
from nyaya_verify.connectors.finsynth import CLAIM_LEVEL_FAULTS, FinsynthDataset
from nyaya_verify.sdk import Nyaya

ROOT = Path(__file__).parents[1] / "dataset" / "releases" / "v0.1-small"
pytestmark = pytest.mark.skipif(not ROOT.exists(), reason="finsynth release not present")


@pytest.fixture(scope="module")
def ds():
    return FinsynthDataset(ROOT)


@pytest.mark.parametrize("domain", ["screening", "aml", "fraud"])
def test_cases_validate_and_carry_gold(ds, domain):
    items = list(ds.cases(domain, limit=5))
    assert len(items) == 5
    for lc in items:
        assert lc.case.domain == domain and lc.gold["decision"] and lc.case.evidence


def test_agent_outputs_map_to_verifiable_arguments(ds):
    n = Nyaya(packs={d: d for d in ("screening", "aml")})
    for d in ("screening", "aml"):
        for r in ds.agent_outputs(d, limit=8):
            v = n.verify_argument(d, r.case, r.argument)
            assert v.verdict in {"accept", "repair", "escalate", "reject"}


def test_benchmark_headlines_are_stable_and_honest():
    r = evaluate(FinsynthDataset(ROOT))
    scr = r["outputs"]["screening"]["decidable"]
    assert scr["control_accept_rate"] == 1.0
    assert scr["fault_recall"]["claims_dob_match"]["recall"] == 1.0
    aml = r["outputs"]["aml"]["decidable"]["fault_recall"]
    # claim-level faults are labelled not-scored; they must not be reported as detections
    assert all("not scored" in k for k in aml if k.split(" ")[0] in CLAIM_LEVEL_FAULTS)
    # coverage is reported per domain, including where the pack cannot decide
    assert r["coverage"]["aml"]["undecidable"] > 100 and r["coverage"]["fraud"]["undecidable"] > 50


def test_connector_registers_as_plugin(ds):
    from types import SimpleNamespace
    n = Nyaya()
    ep = SimpleNamespace(group="nyaya_verify.datasets", name="finsynth", load=lambda: lambda: ds)
    from nyaya_verify.plugins import load_plugins
    assert load_plugins(n, entry_points=[ep]).loaded == ["nyaya_verify.datasets:finsynth"]
    assert next(n.dataset("finsynth").cases("screening", limit=1)).case.domain == "screening"
