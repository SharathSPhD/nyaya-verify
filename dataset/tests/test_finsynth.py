import hashlib
import json
import random

from finsynth import aml, faults, oracle, release, screening, fraud, quality


def _led(seed=1):
    return aml.build(random.Random(seed), "tiny")


def test_deterministic(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    release.generate(a, "tiny", 3); release.generate(b, "tiny", 3)
    ma, mb = (json.loads((d / "MANIFEST.json").read_text()) for d in (a, b))
    assert ma == mb


def test_integrity_and_labels():
    r = quality.integrity(_led())
    assert r["bad_foreign_keys"] == 0 and r["label_inconsistencies"] == 0 and r["unique_txn_ids"]


def test_synthetic_identifiers_only():
    s = quality.synthetic_id_scan(_led())
    assert s["violations"] == {}


def test_oracle_agrees_with_every_seeded_label():
    led = _led(); ix = {t["txn_id"]: t for t in led.txns}; sch = {s["scheme_id"]: s for s in led.schemes}
    for r in faults.produce(random.Random(2), led, 20):
        v = oracle.verify(r, ix, sch)
        assert (not v) if r["fault_class"] is None else (r["fault_class"] in v), (r["fault_class"], v)


def test_every_fault_class_present():
    out = faults.produce(random.Random(2), _led(), 5)
    assert {r["fault_class"] for r in out if r["fault_class"]} == set(faults.FAULTS)


def test_screening_oracle():
    d = screening.build(random.Random(1), 80, 800); al = {a["alert_id"]: a for a in d["alerts"]}
    for r in screening.outputs(random.Random(1), d, 10):
        v = screening.oracle(r, al)
        assert (not v) if r["fault_class"] is None else (r["fault_class"] in v)


def test_fraud_has_decoys_and_fraud():
    f = fraud.build(random.Random(1), 300)
    assert any(t["label"] for t in f["txns"]) and any(t["decoy_type"] for t in f["txns"])


def test_decoys_trigger_baseline_rules():
    r = quality.rule_baseline(aml.build(random.Random(1), "small"))
    assert r["decoy_false_alert_rate"] > 0   # hard negatives must not be trivially separable


def test_calibration_file_loaded_with_provenance():
    import json
    from finsynth import common
    d = json.loads((__import__("pathlib").Path(common.__file__).parent / "data" / "countries.json").read_text())
    assert "CC BY 4.0" in d["licence"] and set(d["countries"]) >= {c for t in common.COUNTRIES.values() for c in t}
    assert len(common._weights("A")) == len(common.COUNTRIES["A"]) and common._weights("A")[0] != 1.0
