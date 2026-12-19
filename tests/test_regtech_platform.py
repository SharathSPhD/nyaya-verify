"""ML tier, evidence pipeline, REST/MCP wiring and the end-to-end path: regtech evidence -> verifier."""
import json
import threading
import urllib.request
from pathlib import Path

import pytest

from nyaya_verify.regtech import MLTier, RegTech, WatchEntry, enrich_case
from nyaya_verify.regtech import api as rtapi
from nyaya_verify.regtech import data as D
from nyaya_verify.regtech.ml import auc, recall_at_precision, split
from nyaya_verify.regtech.train import train_all

ROOT = Path(__file__).parents[1]
REL = ROOT / "dataset" / "releases" / "v0.1-small"
needs_release = pytest.mark.skipif(not REL.exists(), reason="finsynth release not present")


# ------------------------------------------------------------------ ML primitives
def toy(n=400, seed=1):
    import random
    r = random.Random(seed)
    rows, ys = [], []
    for _ in range(n):
        y = int(r.random() < 0.25)
        rows.append({"a": r.gauss(2.5 * y, 1), "b": r.gauss(0, 1)})
        ys.append(y)
    return rows, ys


def test_auc_and_recall_at_precision_known_values():
    assert auc([0.1, 0.2, 0.8, 0.9], [0, 0, 1, 1]) == 1.0
    assert auc([0.5, 0.5], [0, 1]) == 0.5
    assert recall_at_precision([0.9, 0.8, 0.1], [1, 1, 0], 0.9) == 1.0


@pytest.mark.parametrize("kind", ["logistic", "gbt"])
def test_models_learn_and_roundtrip(kind, tmp_path):
    rows, ys = toy()
    a, b, c, d = split(rows, ys)
    t = MLTier.train(a, b, kind=kind)
    assert t.evaluate(c, d)["auc"] > 0.85
    t.save(tmp_path / "m.json")
    t2 = MLTier.load(tmp_path / "m.json")
    assert all(t.score(r) == t2.score(r) for r in c[:20])
    assert t.explain(c[0])[0][0] == "a"                    # the informative feature dominates


def test_training_is_deterministic_and_split_stratified():
    rows, ys = toy()
    assert MLTier.train(rows, ys, kind="gbt").to_dict() == MLTier.train(rows, ys, kind="gbt").to_dict()
    a, b, c, d = split(rows, ys, 0.3, 0)
    assert abs(sum(d) / len(d) - sum(ys) / len(ys)) < 0.03 and len(a) + len(c) == len(rows)


def test_anomaly_flags_outliers_without_labels():
    rows, _ = toy()
    t = MLTier.train([r for r, y in zip(*toy()) if not y], kind="anomaly")
    assert t.score({"a": 15, "b": 0}) > 0.9 > t.score({"a": 0, "b": 0})


# ------------------------------------------------------------------ trained on finsynth
@needs_release
def test_train_all_beats_rules_and_saves(tmp_path):
    rep = train_all(REL, tmp_path)
    m = rep["modules"]
    assert m["aml"]["ml"]["auc"] > 0.9 and m["aml"]["ml"]["auc"] > m["aml"]["rule_auc"] + 0.1
    assert m["screening"]["ml"]["precision"] > m["screening"]["rules"]["precision"]
    assert all((tmp_path / f"{k}.json").exists() for k in m) and (tmp_path / "metrics.json").exists()


@needs_release
def test_aml_features_exclude_account_ids():
    rows, ys, ids, _ = D.aml_training(REL)
    assert ids and all(i not in r for r in rows[:5] for i in ids[:5]) and not any("account" in k for k in rows[0])


# ------------------------------------------------------------------ facade and evidence
@pytest.fixture(scope="module")
def rt():
    return RegTech.from_config(ROOT / "configs" / "regtech.yaml", [
        WatchEntry("W1", "Muammar Gaddafi", "sanctions", "1942-06-07", "LY", ["Muammar Al-Qadhafi"])])


def test_screen_outcome_and_evidence(rt):
    from datetime import datetime
    o = rt.screen("Muammar Qadhafi", "1942-01-01", "LY")
    assert o.disposition == "alert" and o.hits[0].entry_id == "W1"
    ev = o.evidence("C", datetime(2026, 6, 1))[0]
    assert ev.source == "regtech.screening" and ev.facts["rt_screen_entry"] == "W1"
    assert all(k.startswith("rt_") for k in ev.facts)                       # no catalogue collisions
    assert rt.screen("Mary Jones").disposition == "clear"


def test_enrich_case_replaces_by_id(rt):
    from datetime import datetime

    from tests.helpers import make
    case, _ = make("screening", 3)
    t = datetime(2026, 6, 1)
    ev = rt.screen("Muammar Qadhafi").evidence("C", t)
    c1 = enrich_case(case, ev)
    c2 = enrich_case(c1, ev)
    assert len(c1.evidence) == len(case.evidence) + 1 == len(c2.evidence) and case.evidence != c1.evidence


def test_aml_outcome_has_txn_ids_in_evidence(rt):
    from datetime import datetime, timedelta

    from nyaya_verify.regtech import Txn
    t0 = datetime(2026, 3, 1)
    tx = [Txn(f"S{i}", t0 + timedelta(days=i), "EXT", "A", 9500, "cash_deposit") for i in range(4)]
    o = rt.monitor_account("A", tx, 3000)
    ev = o.evidence("A", t0)[0]
    assert o.disposition in ("review", "alert") and "structuring" in ev.facts["rt_aml_scenarios"]
    assert set(ev.facts["rt_aml_txn_ids"]) == {"S0", "S1", "S2", "S3"}


def test_models_combine_with_rules(tmp_path):
    rows, ys = toy()
    MLTier.train(rows, ys, kind="gbt").save(tmp_path / "fraud.json")
    r2 = RegTech.from_config({"ml": {"combine": "max"}}, models_dir=tmp_path)
    assert "fraud" in r2.models and "aml" not in r2.models


# ------------------------------------------------------------------ API, REST, MCP
SCREEN = {"name": "Vladimir Putin", "dob": "1952-10-07", "country": "RU",
          "watchlist": [{"id": "W2", "name": "Vladimir Putin", "list_type": "pep", "dob": "1952-10-07",
                         "country": "RU"}]}


def test_api_screen_inline_watchlist_returns_evidence():
    out = rtapi.run("screen", {**SCREEN, "decision_time": "2026-06-01T12:00:00"})
    assert out["disposition"] == "alert" and out["evidence"][0]["id"] == "RT-SCR"
    with pytest.raises(KeyError):
        rtapi.run("nope", {})


def test_rest_endpoint_and_openapi():
    from nyaya_verify.sdk import Nyaya
    from nyaya_verify.server import make_app
    s = make_app(Nyaya(), port=0)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        u = f"http://127.0.0.1:{s.server_address[1]}"
        req = urllib.request.Request(u + "/v1/regtech/screen", data=json.dumps(SCREEN).encode())
        assert json.loads(urllib.request.urlopen(req).read())["hits"][0]["entry_id"] == "W2"
        assert "/v1/regtech/{op}" in json.loads(urllib.request.urlopen(u + "/v1/openapi.json").read())["paths"]
        bad = urllib.request.Request(u + "/v1/regtech/zzz", data=b"{}")
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(bad)
        assert e.value.code == 404
    finally:
        s.shutdown()


def test_mcp_tools_listed_and_callable():
    from nyaya_verify.mcp_server import TOOLS, McpServer
    from nyaya_verify.sdk import Nyaya
    assert {"regtech_screen", "regtech_aml", "regtech_fraud"} <= {t["name"] for t in TOOLS}
    srv = McpServer(Nyaya())
    r = srv.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                    "params": {"name": "regtech_screen", "arguments": SCREEN}})
    assert not r["result"]["isError"] and r["result"]["structuredContent"]["hits"][0]["entry_id"] == "W2"


# ------------------------------------------------------------------ the process map, end to end
@needs_release
def test_regtech_evidence_then_verifier_end_to_end():
    """data (finsynth) -> software+ML tier -> evidence on the case -> agent argument -> verifier."""
    from datetime import datetime

    from nyaya_verify.connectors.finsynth import FinsynthDataset
    from nyaya_verify.sdk import Nyaya
    ds = FinsynthDataset(REL)
    rt = RegTech.from_config(ROOT / "configs" / "regtech.yaml", D.load_watchlist(REL))
    n = Nyaya(packs={"screening": "screening"})
    checked = 0
    for r in ds.agent_outputs("screening", limit=25):
        if r.kind != "control":
            continue
        base = n.verify_argument("screening", r.case, r.argument).verdict
        c, w = r.case.entities[0].attributes, r.case.entities[1].attributes
        out = rt.screen(c["name"], c.get("dob"), c.get("nationality"))
        case2 = enrich_case(r.case, out.evidence("C", r.case.decision_time))
        assert any(e.source == "regtech.screening" for e in case2.evidence)
        assert n.verify_argument("screening", case2, r.argument).verdict == base   # evidence is additive
        checked += 1
    assert checked >= 5


def test_lightgbm_backend_roundtrip(tmp_path):
    pytest.importorskip("lightgbm")
    rows, ys = toy()
    a, b, c, d = split(rows, ys)
    t = MLTier.train(a, b, kind="lightgbm")
    assert t.evaluate(c, d)["auc"] > 0.8
    t.save(tmp_path / "l.json")
    assert MLTier.load(tmp_path / "l.json").score(c[0]) == pytest.approx(t.score(c[0]))
    assert t.explain(c[0])[0][0] in ("a", "b")
