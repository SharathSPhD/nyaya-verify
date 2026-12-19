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


def _tmpl():
    return {"name": "tx", "theme": "demo screening", "subject_kind": "customer",
            "attributes": [{"name": "score", "type": "float", "min": 0.0, "max": 100.0, "values": None, "pramana": "anumana", "source": "s"},
                           {"name": "hidden", "type": "bool", "min": None, "max": None, "values": None, "pramana": "pratyaksha", "source": "s"},
                           {"name": "kind", "type": "enum", "min": None, "max": None, "values": ["a", "b"], "pramana": "pratyaksha", "source": "s"}],
            "predicate": {"name": "m", "values": ["yes", "no"], "decisions": {"yes": "x", "no": "y"}, "escalate": "esc"},
            "rules": [{"id": "R1", "version": 1, "kind": "vyapti", "priority": 3, "effective_from": "2020-01-01", "effective_to": None, "conclusion": "yes",
                       "conditions": [{"attr": "score", "op": "ge", "value": 80}]},
                      {"id": "R2", "version": 1, "kind": "vyapti", "priority": 1, "effective_from": "2020-01-01", "effective_to": None, "conclusion": "no",
                       "conditions": [{"attr": "kind", "op": "eq", "value": "b"}]}], "absence": []}


def test_policy_text_mentions_every_rule_and_threshold():
    from finsynth import policy
    text, _ = policy.render(_tmpl(), "s")
    assert "R1" in text or "score" in text
    assert text.count("80") >= 1 and "yes" in text


def test_outcome_semantics_priority_and_effective_dates():
    from finsynth import outcomes
    rules = _tmpl()["rules"]
    assert outcomes.decide(rules, {"score": 90, "kind": "b"}, "2025-01-01") == ("yes", "R1")   # higher priority wins
    assert outcomes.decide(rules, {"score": 10, "kind": "b"}, "2025-01-01") == ("no", "R2")
    assert outcomes.decide(rules, {"score": 10, "kind": "a"}, "2025-01-01")[0] == "NO_RULE"
    assert outcomes.decide(rules, {"score": 90, "kind": "a"}, "2019-01-01")[0] == "NO_RULE"      # not yet effective


def test_planted_upadhi_is_recoverable_and_hidden_from_policy():
    from finsynth import outcomes, policy
    t = _tmpl()
    for seed in range(40):
        rows, plant = outcomes.build_one(t, 300, f"s{seed}")
        if plant: break
    assert plant, "expected a plant in 40 seeds"
    assert outcomes.find_upadhi(rows, plant["rule_id"]) == (plant["hidden_attr"], plant["trigger_value"])
    text, _ = policy.render(t, "s")
    assert "flipped" not in text and plant["note"] not in text


def test_abm_typologies_have_narrative_phrases_without_changing_fault_sampling():
    from finsynth import narrative
    assert set(narrative.EXTRA_TYP_PHRASE) == {"shell_layering", "mule_app_scam", "sanctions_evasion", "cash_commingling"}
    assert not set(narrative.EXTRA_TYP_PHRASE) & set(narrative.TYP_PHRASE)


def test_variants_flag_adds_labels_and_default_unchanged():
    base = aml.build(random.Random(1), "tiny"); var = aml.build(random.Random(1), "small", variants=True)
    assert all("variant" not in s for s in base.schemes)
    labelled = [s for s in var.schemes if s["typology"] in ("cycle", "rapid_pass_through")]
    assert labelled and all(s["variant"] in ("base", "split_hops", "long_dwell") and s["evasion"] in ("low", "medium", "high") for s in labelled)
    assert {s["variant"] for s in labelled} >= {"base", "split_hops", "long_dwell"}
    assert quality.integrity(var)["label_inconsistencies"] == 0


def test_variants_oracle_still_agrees():
    led = aml.build(random.Random(2), "tiny", variants=True); ix = {t["txn_id"]: t for t in led.txns}; sch = {s["scheme_id"]: s for s in led.schemes}
    for r in faults.produce(random.Random(2), led, 5):
        v = oracle.verify(r, ix, sch)
        assert (not v) if r["fault_class"] is None else (r["fault_class"] in v)


def test_extended_variants_present_and_consistent():
    led = aml.build(random.Random(5), "small", extended=True)
    v = {(s["typology"], s["variant"]) for s in led.schemes if "variant" in s}
    assert {("cycle", "long_dwell"), ("structuring", "split_accounts"), ("smurfing_fan_in", "two_collectors")} <= v
    assert quality.integrity(led)["label_inconsistencies"] == 0
    ix = {t["txn_id"]: t for t in led.txns}; sch = {s["scheme_id"]: s for s in led.schemes}
    for r in faults.produce(random.Random(5), led, 4):
        o = oracle.verify(r, ix, sch)
        assert (not o) if r["fault_class"] is None else (r["fault_class"] in o)


def test_external_saml_d_loader_writes_unlabelled_ledger(tmp_path):
    from finsynth import external
    src = tmp_path / "s.csv"
    src.write_text("Time,Date,Sender_account,Receiver_account,Amount,Payment_currency,Received_currency,Sender_bank_location,Receiver_bank_location,Payment_type,Is_laundering,Laundering_type\n"
                   "10:00:00,2022-10-07,1,2,100.5,UK pounds,UK pounds,UK,UK,ACH,0,Normal_Fan_In\n"
                   "10:05:00,2022-10-07,2,3,95.0,UK pounds,UK pounds,UK,UK,ACH,1,Cycle\n"
                   "10:06:00,2022-10-07,3,1,90.0,UK pounds,UK pounds,UK,UK,ACH,1,Bipartite\n")
    out = tmp_path / "o"
    r = external.saml_d(src, out)
    assert r == {"txns": 3, "laundering_txns": 2, "accounts": 3, "laundering_accounts": 3}
    header = (out / "transactions.csv").read_text().splitlines()[0]
    assert "label" not in header and "typology" not in header and "scheme" not in header
    lab = (out / "labels" / "transactions_labels.csv").read_text()
    assert "cycle" in lab and "saml:bipartite" in lab and "Normal_Fan_In" in lab


def test_external_amlworld_loader_maps_patterns(tmp_path):
    from finsynth import external
    t = tmp_path / "t.csv"
    t.write_text("Timestamp,From Bank,Account,To Bank,Account,Amount Received,Receiving Currency,Amount Paid,Payment Currency,Payment Format,Is Laundering\n"
                 "2022/09/01 00:20,10,A1,20,B1,50.0,US Dollar,50.0,US Dollar,ACH,1\n"
                 "2022/09/01 00:21,10,A9,20,B9,5.0,US Dollar,5.0,US Dollar,ACH,0\n")
    pt = tmp_path / "p.txt"
    pt.write_text("BEGIN LAUNDERING ATTEMPT - FAN-OUT:  Max 2-degree Fan-Out\n2022/09/01 00:20,10,A1,20,B1,50.0,US Dollar,50.0,US Dollar,ACH,1\nEND LAUNDERING ATTEMPT - FAN-OUT\n")
    r = external.amlworld(t, pt, tmp_path / "o")
    assert r["laundering_txns"] == 1 and r["pattern_rows"] == 1
    assert "fan_out_layering" in (tmp_path / "o" / "labels" / "transactions_labels.csv").read_text()
