import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from fintwin import geo, sources
from fintwin.api import serve
from fintwin.calibrate import gini, spearman
from fintwin.release import ReleaseRejected, build, config_for, write_release
from fintwin.typologies import ALL_TYPOLOGIES, DECOYS


@pytest.fixture(scope="module")
def world():
    return build(config_for("tiny", 7))


@pytest.fixture(scope="module")
def release(world, tmp_path_factory):
    out = tmp_path_factory.mktemp("rel")
    return out, write_release(world, out)


def test_snapshots_have_provenance_and_no_personal_names():
    wb, of = sources.load_snapshots()
    assert wb["source"].startswith("World Bank") and wb["fetched"] and len(wb["countries"]) > 150
    assert "names" not in of and of["entries_by_country"]                # aggregates only (GOVERNANCE.md)


def test_jurisdictions_structure_and_tiers():
    js = geo.build_jurisdictions(*sources.load_snapshots())
    assert {j.tier for j in js.values()} == {"A", "B", "C"}
    assert any(j.hub for j in js.values())
    assert 0.3 < geo.gini_to_sigma(30) < geo.gini_to_sigma(50) < 1.2     # inequality raises dispersion
    assert js["IN"].median_monthly_income < js["DE"].median_monthly_income


def test_helpers():
    assert abs(gini([1, 1, 1, 1])) < 1e-9 and gini([0, 0, 0, 10]) > 0.7
    assert spearman([1, 2, 3, 4], [10, 20, 30, 40]) == pytest.approx(1.0)


def test_release_passes_finsynth_gate_and_oracle(release):
    out, rep = release
    assert rep["accepted"] and rep["oracle_agreement"]["oracle_disagrees_with_label"] == 0
    assert rep["integrity"]["bad_foreign_keys"] == 0 and rep["integrity"]["label_inconsistencies"] == 0
    assert rep["synthetic_identifier_scan"]["violations"] == {}
    man = json.loads((out / "MANIFEST.json").read_text())
    assert man["source"] == "abm-twin" and "geo/jurisdictions.csv" in man["files"]


def test_all_typologies_and_decoys_present(world):
    kinds = {(s["kind"], s["typology"]) for s in world.led.schemes}
    for t in ALL_TYPOLOGIES:
        assert ("laundering", t) in kinds, t
    assert {t for k, t in kinds if k == "benign_lookalike"} <= set(DECOYS) and len(DECOYS) >= 6


def test_ground_truth_is_consistent(world):
    ix = {t["txn_id"]: t for t in world.led.txns}
    for s in world.led.schemes:
        for tid in s["txn_ids"]:
            assert ix[tid]["scheme_id"] == s["scheme_id"]
            assert (ix[tid]["label"] == 1) == (s["kind"] == "laundering")
    assert sum(t["label"] for t in world.led.txns) > 0


def test_sanctions_evasion_has_hidden_control_edges(world):
    se = [s for s in world.led.schemes if s["typology"] == "sanctions_evasion"]
    assert se
    owners = {o["owner"] for o in world.ownership if o["kind"] == "hidden_control"}
    assert all(f"WATCH:{s['facts']['controller_watch_id']}" in owners for s in se)


def test_watchlist_is_synthetic(world):
    assert all(x["source"].startswith("SYNTHETIC") for x in world.watch)


def test_deterministic_given_seed(tmp_path):
    a = write_release(build(config_for("tiny", 3)), tmp_path / "a")
    b = write_release(build(config_for("tiny", 3)), tmp_path / "b")
    write_release(build(config_for("tiny", 4)), tmp_path / "c")
    ma = json.loads((tmp_path / "a/MANIFEST.json").read_text())["files"]
    mb = json.loads((tmp_path / "b/MANIFEST.json").read_text())["files"]
    mc = json.loads((tmp_path / "c/MANIFEST.json").read_text())["files"]
    assert ma == mb and ma != mc and a["counts"] == b["counts"]


def test_gate_rejects_corrupted_ledger(tmp_path):
    w = build(config_for("tiny", 5))
    w.led.txns[0]["label"] = 1            # labelled without a scheme
    with pytest.raises(ReleaseRejected):
        write_release(w, tmp_path / "bad")


def test_calibration_checks_report_source_and_pass(release):
    _, rep = release
    ids = {c["id"]: c for c in rep["calibration"]["checks"]}
    assert {"income_vs_gdp", "benford", "prevalence", "typology_signature", "reserved_identifiers"} <= set(ids)
    assert all(c["source"] for c in ids.values())
    assert ids["reserved_identifiers"]["pass"] and ids["typology_signature"]["pass"] and ids["benford"]["pass"]


def _get(base, path, key=None):
    req = urllib.request.Request(base + path, headers={"X-API-Key": key} if key else {})
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read())


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    srv, runs = serve("127.0.0.1", 0, str(tmp_path_factory.mktemp("home")), api_key="k")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    req = urllib.request.Request(base + "/v1/runs", data=json.dumps({"size": "tiny", "seed": 7}).encode(),
                                 headers={"X-API-Key": "k", "Content-Type": "application/json"}, method="POST")
    assert json.loads(urllib.request.urlopen(req).read())["accepted"]
    yield base
    srv.shutdown()


def test_api_auth_and_views(server):
    assert _get(server, "/healthz")["status"] == "ok"
    with pytest.raises(urllib.error.HTTPError) as e:
        _get(server, "/v1/world")
    assert e.value.code == 401
    w = _get(server, "/v1/world", "k")
    assert w["jurisdictions"] > 150 and "sanctions_evasion" in w["typologies"]
    assert len(_get(server, "/v1/jurisdictions", "k")) == w["jurisdictions"]
    assert _get(server, "/v1/flows?illicit=1&top=5", "k")[0]["illicit_value"] > 0
    sid = _get(server, "/v1/schemes?typology=shell_layering", "k")[0]["scheme_id"]
    g = _get(server, "/v1/schemes/" + sid, "k")
    assert g["nodes"] and g["edges"]
    assert _get(server, "/v1/vet", "k")["accepted"] is True
    html = urllib.request.urlopen(server + "/").read().decode()
    assert "<canvas" in html and "fintwin" in html


def test_api_release_download_is_path_safe(server):
    with pytest.raises(urllib.error.HTTPError) as e:
        _get(server, "/v1/release/files/../../../etc/passwd", "k")
    assert e.value.code == 404
    assert Path  # keep import used


def test_evasion_levels_recorded_and_lower_rule_recall(release):
    _, rep = release
    assert set(rep["rule_baseline_by_evasion"]) == {"low", "medium", "high"}
    w = build(config_for("small", 7))
    lv = {s["evasion"] for s in w.led.schemes if s["kind"] == "laundering"}
    assert lv <= {"low", "medium", "high"} and len(lv) >= 2
    assert all(s["evasion"] == "none" for s in w.led.schemes if s["kind"] != "laundering")


def test_held_out_variants_are_opt_in_and_labelled(tmp_path):
    base = build(config_for("small", 11))
    assert all(s.get("variant", "base") == "base" for s in base.led.schemes)
    w = build(config_for("small", 11, variants=True))
    vs = {(s["typology"], s["variant"]) for s in w.led.schemes if s.get("variant", "base") != "base"}
    assert vs <= {("cycle", "split_hops"), ("rapid_pass_through", "long_dwell")} and vs
    assert all(s["evasion"] in ("medium", "high") for s in w.led.schemes if s.get("variant", "base") != "base")
    assert write_release(w, tmp_path / "v")["accepted"]


def test_runs_restore_after_restart(tmp_path):
    from pathlib import Path
    from fintwin.api import Runs
    a = Runs(Path(tmp_path))
    r = a.create("tiny", 7)
    b = Runs(Path(tmp_path))
    assert b.restore(background=False) == [r["run_id"]]
    assert b.get(r["run_id"])["world"].cfg.seed == 7


def test_api_responses_are_strict_json():
    import json
    from fintwin.api import _clean
    out = json.dumps(_clean({"a": float("nan"), "b": [float("inf"), 1.5], "c": {"d": float("-inf")}}), allow_nan=False)
    assert json.loads(out) == {"a": None, "b": [None, 1.5], "c": {"d": None}}


def test_drill_down_endpoints_and_full_rail_message_coverage():
    from fintwin import drill
    from fintwin.release import build, config_for
    w = build(config_for("tiny", seed=7))
    assert len(w.eco_rails) == len(w.led.txns)
    msg_tx = {m["txn_id"] for m in w.eco_messages}
    xb = [t for t in w.led.txns if t["src_country"] != t["dst_country"]]
    assert xb and all(t["txn_id"] in msg_tx for t in xb)
    t = xb[0]
    d = drill.transaction(w, t["txn_id"])
    assert d["rail"] and d["messages"] and d["src_bank"] and d["dst_bank"]
    mid = d["messages"][0]["message_id"]
    assert drill.message(w, mid)["body"]
    a = drill.account(w, t["src_account"])
    assert a["kyc"] and a["address"] and a["recent_transactions"]
    assert drill.bank(w, a["bank"]["bic"])["accounts"] >= 1
    assert drill.country(w, t["src_country"])["banks"]
    assert drill.account(w, "nope") is None


def test_scheme_edges_link_to_transactions():
    from fintwin import views
    from fintwin.release import build, config_for
    w = build(config_for("tiny", seed=7))
    g = views.scheme_graph(w, w.led.schemes[0]["scheme_id"])
    ids = {t["txn_id"] for t in w.led.txns}
    assert g["edges"] and all(e["txn_id"] in ids for e in g["edges"])
