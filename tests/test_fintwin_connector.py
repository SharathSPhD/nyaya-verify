"""fintwin dataset connector: the twin's finsynth-schema release flows through the platform unchanged."""
import json
import threading
from pathlib import Path

import pytest

from nyaya_verify.connectors.fintwin import FintwinDataset, fetch_release, vet
from nyaya_verify.sdk import Nyaya

ROOT = Path(__file__).parents[1] / "twin" / "releases" / "v0.1-tiny"
pytestmark = pytest.mark.skipif(not ROOT.exists(), reason="twin release not present")


@pytest.fixture(scope="module")
def ds():
    return FintwinDataset(ROOT)


@pytest.mark.parametrize("domain", ["screening", "aml", "fraud"])
def test_cases_validate_and_are_tagged(ds, domain):
    items = list(ds.cases(domain, limit=5))
    assert len(items) == 5
    for lc in items:
        assert lc.case.domain == domain and lc.gold["decision"] and lc.case.meta["source"] == "abm-twin"


def test_twin_only_typologies_are_exposed(ds):
    typ = {lc.meta["typology"] for lc in ds.cases("aml")}
    assert {"shell_layering", "mule_app_scam", "sanctions_evasion", "cash_commingling"} <= typ


def test_release_geo_gives_fraud_features_for_any_country(ds):
    assert ds._geo.get("BR") and len(ds._geo) > 150          # built-in table has ~20 countries


def test_vet_reports_coverage_per_typology(ds):
    v = vet(ds)
    assert set(v["coverage"]) == {"screening", "aml", "fraud"}
    assert "sanctions_evasion" in v["coverage"]["aml"]


def test_agent_outputs_verify(ds):
    n = Nyaya(packs={d: d for d in ("screening", "aml")})
    for d in ("screening", "aml"):
        for r in ds.agent_outputs(d, limit=6):
            assert n.verify_argument(d, r.case, r.argument).verdict in {"accept", "repair", "escalate", "reject"}


def test_pull_release_over_the_twin_api(tmp_path):
    fintwin = pytest.importorskip("fintwin.api")
    srv, runs = fintwin.serve("127.0.0.1", 0, str(tmp_path / "home"))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        runs.create("tiny", 7)
        d = fetch_release(f"http://127.0.0.1:{srv.server_address[1]}", dest=tmp_path / "dl")
        assert json.loads((d / "MANIFEST.json").read_text())["source"] == "abm-twin"
        assert next(iter(FintwinDataset(d).cases("aml", limit=1)))
    finally:
        srv.shutdown()
