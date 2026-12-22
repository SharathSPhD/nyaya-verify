"""Optional AML context blocks: computed from records, unknown when missing, and no change to default decisions."""
import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from nyaya_verify.builtin import builtin_features, load_builtin
from nyaya_verify.core.context_facts import CONTEXT_FACTS, compute
from nyaya_verify.intake import build_case
from nyaya_verify.sdk import Nyaya

AML = Path(__file__).parents[1] / "examples/aml"
STORE = builtin_features()
GOOD = json.loads((AML / "argument_good.json").read_text())
T = datetime(2026, 6, 1, 12)


def day(n):
    return (T - timedelta(days=n)).isoformat()


def blocks():
    src = {"source": "bank", "as_of": day(1)}
    return {
        "kyc_profile": {**src, "expected_monthly_turnover_eur": 1000, "expected_busiest_month_eur": 4000},
        "relationships": {**src, "records": [{"counterparty": "P1", "relation": "supplier"}]},
        "counterparty_inflows": {**src, "parties_covered": ["P2"],
                                 "records": [{"party": "P2", "from_party": "P1", "amount_eur": 5, "date": day(10)}]},
        "adverse_media": {**src, "records": [{"date": day(9), "identity_match": False}]},
    }


def attributes(**extra):
    txs = [{"ts": day(2), "amount": 3000, "type": "wire_in", "counterparty": "P1"},
           {"ts": day(3), "amount": 1000, "type": "wire_in", "counterparty": "P9"}]
    return {"transactions": txs, **blocks(), **extra}


def test_the_facts():
    got = {n: compute(n, attributes(), T, "A") for n in CONTEXT_FACTS}
    assert got == {"turnover_over_expected_ratio": 4.0, "month_over_expected_ratio": 1.0, "related_counterparty_share": 0.75,
                   "payer_concentration": 0.75, "shared_payer_share": 0.75, "media_identity_matched": False}


@pytest.mark.parametrize("name, block", [(n, b) for n, (_, bs) in CONTEXT_FACTS.items() for b in bs])
@pytest.mark.parametrize("broken", ["absent", "no source", "from the future", "empty"])
def test_missing_is_unknown_not_clean(name, block, broken):
    a = attributes()
    if broken == "absent":
        del a[block]
    elif broken == "no source":
        del a[block]["source"]
    elif broken == "from the future":
        a[block]["as_of"] = day(-1)
    else:
        a[block] = {"source": "bank", "as_of": day(1)}
    assert compute(name, a, T, "A") is None


def test_looked_and_found_none_is_a_fact_but_nobody_looked_is_not():
    a = attributes()
    a["relationships"]["records"] = []
    assert compute("related_counterparty_share", a, T, "A") == 0.0
    a["counterparty_inflows"]["parties_covered"] = []
    assert compute("shared_payer_share", a, T, "A") is None
    a["adverse_media"]["records"] = [{"date": day(9)}]
    assert compute("media_identity_matched", a, T, "A") is None


def record(**extra):
    r = json.loads((AML / "record.json").read_text())
    r["entities"][0]["attributes"].update(extra)
    return r


def test_default_pack_reads_none_of_them_and_decides_the_same():
    used = {c.attr for r in load_builtin("aml").rules for c in r.when.all}
    assert not used & set(CONTEXT_FACTS)
    plain, _ = build_case(record(), STORE)
    rich, _ = build_case(record(**blocks()), STORE)
    added = {a for e in rich.evidence for a in e.facts} - {a for e in plain.evidence for a in e.facts}
    assert added and added <= set(CONTEXT_FACTS)
    for name in ("argument_good", "argument_bad"):
        arg = json.loads((AML / f"{name}.json").read_text())
        one, two = (Nyaya().verify("aml", c, arg).trace for c in (plain, rich))
        assert (one.verdict, [f.message for f in one.findings]) == (two.verdict, [f.message for f in two.findings])


def test_each_fact_keeps_its_source_and_date():
    case, _ = build_case(record(**blocks()), STORE)
    by = {a: e for e in case.evidence for a in e.facts}
    assert by["month_over_expected_ratio"].scope == {"record_sources": ["bank"]}
    assert by["month_over_expected_ratio"].observed_at == datetime.fromisoformat(day(1))


def forged(case, attr, value):
    data = case.model_dump(mode="json")
    data["evidence"].append({"id": "mine", "subject": "A", "pramana": "shabda", "source": "caller", "facts": {attr: value},
                             "observed_at": day(1)})
    return data


@pytest.mark.parametrize("has_records", [True, False])
def test_a_supplied_value_is_not_taken_on_trust(has_records):
    case, _ = build_case(record(**blocks()) if has_records else record(), STORE)
    v = Nyaya().verify("aml", forged(case, "related_counterparty_share", 0.99), GOOD)
    assert not v.accepted and any(f.subtype == "supplied_fact_disagrees" for f in v.trace.findings)
    again, said = build_case({**record(), "evidence": forged(case, "related_counterparty_share", 0.99)["evidence"]}, STORE)
    assert "mine" not in {e.id for e in again.evidence} and any("mine" in s for s in said)


def test_the_accounts_own_payers_are_not_shared_payers():
    a = attributes()
    paid_us = {"party": "A", "from_party": "P9", "amount_eur": 5, "date": day(20)}
    a["counterparty_inflows"]["records"].append(paid_us)
    a["counterparty_inflows"]["parties_covered"] = ["A", "P2"]
    assert compute("shared_payer_share", a, T, "A") == 0.75          # P9 paid only this account
    a["counterparty_inflows"]["parties_covered"] = ["A"]
    assert compute("shared_payer_share", a, T, "A") is None          # nobody else was looked up
    case, _ = build_case(record(counterparty_inflows={**blocks()["counterparty_inflows"], "parties_covered": ["A"],
                                                      "records": [paid_us]}), STORE)
    assert "shared_payer_share" not in {x for e in case.evidence for x in e.facts}
    v = Nyaya().verify("aml", forged(case, "shared_payer_share", 0.5), GOOD)
    assert any(f.subtype == "supplied_fact_disagrees" for f in v.trace.findings)
