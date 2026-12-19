import re
from collections import defaultdict

import pytest

from fintwin import ecosystem, messages as M
from fintwin.release import build, config_for

CANON = dict(msg_ref="REF12345", uetr="3fa85f64-5717-4562-b3fc-2c963f66afa6", value_date="2026-03-21", currency="EUR", amount=12345.6, charges="SHAR",
             debtor=dict(account="XX00SYNT000000000001", name="Borvel Trading Holdings Ltd International", street="12 Kamar Street", town="Berlin", country="DE", agent_bic="SYNBDEM0"),
             creditor=dict(account="XX00SYNT000000000002", name="Shenmai Imports", street="9 Hai Road", town="Hong Kong", country="HK", agent_bic="SYNCHKH0"), remittance="/INV/77")


def test_mt103_and_pacs008_roundtrip():
    p = M.parse_mt103(M.build_mt103(CANON, "SYNBDEM0", "SYNCHKH0"))
    for k in ("msg_ref", "uetr", "value_date", "currency", "amount", "charges", "remittance"):
        assert p[k] == CANON[k], k
    assert p["debtor"]["name"] == CANON["debtor"]["name"] and p["creditor"]["town"] == "Hong Kong"
    q = M.parse_pacs008(M.build_pacs008(CANON, "SYNBDEM0", "SYNCHKH0", "MSG1", "2026-03-21T10:00:00"))
    assert q["amount"] == CANON["amount"] and q["debtor"]["agent_bic"] == "SYNBDEM0" and q["charges"] == "SHAR"
    assert M.validate_canonical(CANON) == []


def test_mt103_charge_codes_and_line_width():
    t = M.build_mt103(CANON, "SYNBDEM0", "SYNCHKH0")
    assert ":71A:SHA" in t
    assert all(len(ln) <= 35 for ln in t.split("\n") if re.match(r"^[123]/", ln))


@pytest.fixture(scope="module")
def w():
    w = build(config_for("tiny", seed=7))
    return w


def test_bics_are_test_bics_and_valid(w):
    assert w.eco_banks and all(M.BIC_RE.match(b["bic"]) and b["bic"][7] == "0" for b in w.eco_banks)


def test_correspondents_exist_for_usd_and_eur(w):
    ccys = {r["currency"] for r in w.eco_corr}
    assert {"USD", "EUR"} <= ccys


def test_ubo_threshold_and_chain_multiplication(w):
    assert all(r["effective_pct"] > 25 for r in w.eco_ubo if r["basis"] == "ownership_gt_25pct")
    # worked example from the KB: 60% x 50% = 30% through a holding
    from collections import defaultdict
    edges = [{"owner": "P1", "owned": "H1", "share": 0.6, "kind": "person"}, {"owner": "H1", "owned": "C1", "share": 0.5, "kind": "company"}]
    owned_by = defaultdict(list)
    for e in edges:
        owned_by[e["owned"]].append(e)
    acc = defaultdict(float)

    def eff(ent, m):
        for e in owned_by.get(ent, []):
            if e["kind"] == "person":
                acc[e["owner"]] += m * e["share"]
            else:
                eff(e["owner"], m * e["share"])
    eff("C1", 1.0)
    assert abs(acc["P1"] - 0.30) < 1e-9


def test_ecosystem_checks_clean_and_layers_nonempty(w):
    c = ecosystem.checks(w)
    assert c["total_violations"] == 0
    for k in ("kyc", "addresses", "rail_rows", "messages", "invoices"):
        assert c["counts"][k] > 0, k
    assert {r["rail"] for r in w.eco_rails} >= {"SWIFT_SERIAL", "SWIFT_COVER"}


def test_every_swift_rail_has_uetr_and_messages(w):
    sw = {r["txn_id"]: r for r in w.eco_rails if r["rail"].startswith("SWIFT")}
    have = {m["txn_id"] for m in w.eco_messages}
    assert sw and set(sw) <= have and all(M.UETR_RE.match(r["uetr"]) for r in sw.values())


def test_imo_check_digit_and_invoice_arithmetic(w):
    ok = [sum(int(x) * k for x, k in zip(d["vessel_imo"][3:9], range(7, 1, -1))) % 10 == int(d["vessel_imo"][9]) for d in w.eco_trade_docs]
    assert sum(ok) / len(ok) > 0.9            # invalid IMOs exist on purpose: phantom shipments and 1 percent lawful data-entry errors
    for i in w.eco_invoices:
        assert abs(i["quantity_kg"] * i["unit_price_usd_per_kg"] - i["invoice_value_usd"]) <= 0.01 * i["invoice_value_usd"] + 1


def test_kyc_has_no_label_leakage_and_rating_rule(w):
    ratings = {r["risk_rating"] for r in w.eco_kyc}
    assert ratings <= {"low", "medium", "high"}
    assert all(r["risk_rating"] == "high" for r in w.eco_kyc if r["pep"])
    assert not any("label" in r or "scheme" in " ".join(r) for r in w.eco_kyc)


def test_release_is_independent_of_python_hash_seed(tmp_path):
    """Regression: str hash() leaked into shared-address postcodes; output must not depend on PYTHONHASHSEED."""
    import json
    import os
    import subprocess
    import sys
    sums = []
    for seed in ("1", "99"):
        out = tmp_path / seed
        subprocess.run([sys.executable, "-m", "fintwin.cli", "generate", "--size", "tiny", "--seed", "7", "--out", str(out)], check=True,
                       env={**os.environ, "PYTHONHASHSEED": seed}, capture_output=True)
        sums.append(json.loads((out / "MANIFEST.json").read_text())["files"])
    assert sums[0] == sums[1]


def test_new_trade_typologies_and_signatures(w):
    typs = {s["typology"] for s in w.led.schemes}
    assert {"trade_under_invoicing", "phantom_shipment", "multiple_invoicing"} <= typs


def test_exception_messages_carry_the_payment_uetr(w):
    from collections import Counter
    c = Counter(m["type"] for m in w.eco_messages)
    assert c["pacs.008"] + c["MT103"] > 0
    ex = [m for m in w.eco_messages if m["type"] in ("pacs.002", "pacs.004", "camt.056", "camt.029", "pacs.009")]
    assert all(M.message_uetr(m["body"]) == m["uetr"] for m in ex)


def test_sar_ctr_rules(w):
    from fintwin import reporting
    from fintwin.model import THRESHOLD
    rep = reporting.run(w)
    assert all(c["total_amount"] > THRESHOLD for c in rep["ctrs"])
    s = reporting.summary(w, rep)
    assert s["late_sars"] == 0
    assert all(a["disposition"] in ("sar_filed", "closed_no_action", "closed_edd_requested") for a in rep["alerts"])
    assert 0 <= s["alert_to_sar_ratio"] <= 1


def test_direct_debit_and_cards_in_ledger():
    w = build(config_for("tiny", seed=7))
    fmts = {t["payment_format"] for t in w.led.txns}
    assert {"DD", "card_purchase"} <= fmts
    rails = {r["txn_id"]: r["rail"] for r in w.eco_rails}
    assert all(rails[t["txn_id"]].startswith("CARD_") for t in w.led.txns if t["payment_format"] == "card_purchase")
    assert all("DD" in rails[t["txn_id"]] or "DEBIT" in rails[t["txn_id"]] or rails[t["txn_id"]] in ("BACS_DD", "PAD") for t in w.led.txns if t["payment_format"] == "DD")
    assert w.eco_mandates and w.eco_cards
    assert checks_ok(w)


def checks_ok(w):
    from fintwin import ecosystem
    return ecosystem.checks(w)["total_violations"] == 0


def test_app_scam_reports_are_victim_payments_within_cap():
    from fintwin import reporting
    w = build(config_for("tiny", seed=7))
    rp = reporting.run(w)
    tx = {t["txn_id"]: t for t in w.led.txns}
    for r in rp["scam_reports"]:
        t = tx[r["txn_id"]]
        assert t["label"] == 1 and t["typology"] == "mule_app_scam"
        assert 0 < r["reimbursed_amount"] <= min(t["amount"], reporting.REIMBURSE_CAP_EUR) + 0.01
        assert r["reported_on"] > t["ts"][:10]


def test_statements_reconcile_and_returns_move_no_money():
    from fintwin import messages as M
    w = build(config_for("tiny", seed=7))
    assert ecosystem.checks(w)["violations"].get("statement_unreconciled", 0) == 0
    types = {s["type"] for s in w.eco_statements}
    assert types == {"camt.053", "MT940"}
    returned = {r["attempt_id"] for r in w.eco_returns}
    assert returned and all(r["reason_code"] == "AM04" for r in w.eco_returns)
    ledger_ids = {t["txn_id"] for t in w.led.txns}
    assert not returned & ledger_ids          # a returned debit is a declined attempt, never a booked ledger entry
    booked = " ".join(s["body"] for s in w.eco_statements if s["type"] == "MT940")
    assert not any(f"NTRF{a}" in booked for a in returned)
    p = M.parse_mt940(M.build_mt940({"ref": "R", "account": "A", "seq": 1, "ccy": "EUR", "opening": 10.0, "closing": 5.5, "from_date": "2026-01-01", "to_date": "2026-01-30",
                                     "entries": [{"date": "2026-01-02", "amount": -4.5, "ref": "T1", "text": "x"}]}, "AAAAUS00"))
    assert p["opening"] + p["entries"][0]["amount"] == p["closing"]


def test_ubo_matches_independent_path_enumeration_with_fractional_chains():
    w = build(config_for("tiny", seed=7))
    edges = defaultdict(list)
    for e in w.eco_edges:
        edges[e["owned"]].append(e)
    assert any(e["kind"] == "company" and e["share"] < 1.0 for e in w.eco_edges)      # fractional chain stakes exist
    cust_of = {a["account_id"]: a["customer_id"] for a in w.led.accounts}

    def paths(node, mult):                       # explicit path enumeration, no shared code with the generator
        for e in edges.get(node, []):
            if e["kind"] == "person":
                yield e["owner"], mult * e["share"]
            else:
                yield from paths(e["owner"], mult * e["share"])
    expected = {}
    for b in w.businesses:
        cid = cust_of[b.account]
        tot = defaultdict(float)
        for p, v in paths(cid, 1.0):
            tot[p] += v
        expected[cid] = {p: v for p, v in tot.items() if v > 0.25}
    got = defaultdict(dict)
    for r in w.eco_ubo:
        if r["basis"] == "ownership_gt_25pct":
            got[r["customer_id"]][r["person_id"]] = r["effective_pct"] / 100
    for cid, exp in expected.items():
        assert set(got.get(cid, {})) == set(exp)
        for p, v in exp.items():
            assert abs(got[cid][p] - v) < 1e-3
