"""`nyaya rule-audit` (docs/INTEGRATE.md): counts per deciding rule over past cases, run locally, pack untouched."""
import copy
import json
import socket
from pathlib import Path

import pytest

from nyaya_verify.builtin import builtin_features, load_builtin
from nyaya_verify.cli import main
from nyaya_verify.rule_audit import audit, read_cases, releases

EX = Path(__file__).parents[1] / "examples" / "aml"
CASE = json.loads((EX / "case.json").read_text())
AML = load_builtin("aml")


def write(path, *items):
    path.write_text("".join((i if isinstance(i, str) else json.dumps(i)) + "\n" for i in items))
    return path


def rows(tmp_path, *items):
    return read_cases(write(tmp_path / "c.jsonl", *items), AML, builtin_features())


def by_rule(report, fired_only=False):
    return {r["rule"]: r for r in report["rules"] if r["fires"] or not fired_only}


def test_counts_agreement_and_leaves_too_few_unjudged(tmp_path):
    got, skipped = rows(tmp_path, *[{"case": CASE, "decision": d} for d in ["file_sar"] * 3 + ["close_alert", None, "escalate_mlro"]])
    report = audit(AML, got)
    assert not skipped and report["cases"] == 6 and report["with_outcome"] == 4 and report["decided_by_a_rule"] == 6
    r = by_rule(report, fired_only=True)["AML-STRUCT"]
    assert (r["fires"], r["fires_with_outcome"], r["agreed"], r["judged"]) == (6, 4, 3, False)
    assert r["precision"][0] == 0.75 and r["precision"][1] < 0.75 < r["precision"][2]
    enough = audit(AML, got[:1] * 30)
    assert by_rule(enough, fired_only=True)["AML-STRUCT"]["judged"]


def test_every_deciding_rule_is_listed_and_hold_only_rules_are_not(tmp_path):
    report = audit(AML, rows(tmp_path, {"case": CASE, "decision": "file_sar"})[0])
    listed = {r["rule"] for r in report["rules"]}
    assert listed == {r.id for r in AML.rules if r.kind == "vyapti" and r.id not in AML.hold_only}
    assert releases(AML, "suspicion", "not_suspicious") and not releases(AML, "suspicion", "suspicious")


def test_a_missing_fact_is_counted_as_unknown(tmp_path):
    bare = {**copy.deepcopy(CASE), "evidence": [e for e in CASE["evidence"] if "documented_source_of_funds" not in e["facts"]]}
    r = next(x for x in audit(AML, rows(tmp_path, {"case": bare, "decision": "file_sar"})[0])["rules"]
             if x["rule"] == "AML-STRUCT" and x["unknown_facts"].get("documented_source_of_funds"))
    assert r["unknown_facts"]["documented_source_of_funds"] == 1.0 and r["could_not_tell"] == 1 and r["fires"] == 0


def test_records_are_turned_into_facts_and_bad_lines_are_named_not_guessed(tmp_path):
    record = json.loads((EX / "record.json").read_text())
    got, skipped = rows(tmp_path, {"case": record, "decision": "file_sar"}, "not json",
                        {"case": record, "decision": "SAR filed"}, {"decision": "file_sar"}, "")
    assert len(got) == 1 and got[0][0].evidence and [s["line"] for s in skipped] == [2, 3, 4]


def test_the_command_is_offline_leaves_the_pack_alone_and_holds_no_case_contents(tmp_path, monkeypatch, capsys):
    pack = tmp_path / "mine.yaml"
    pack.write_text((Path(__file__).parents[1] / "configs" / "packs" / "aml.yaml").read_text())
    before = pack.read_bytes()
    cases = write(tmp_path / "c.jsonl", {"case": CASE, "decision": "file_sar"})

    def no_network(*a, **k):
        raise AssertionError("rule-audit opened a connection")
    monkeypatch.setattr(socket.socket, "connect", no_network)
    monkeypatch.setattr(socket, "getaddrinfo", no_network)
    main(["rule-audit", "aml", str(cases), "--pack", str(pack), "--out", str(tmp_path / "r.json")])
    text = (tmp_path / "r.json").read_text()
    assert pack.read_bytes() == before and "too few" in capsys.readouterr().out
    assert CASE["id"] not in text and all(e["id"] not in text for e in CASE["evidence"])
    for target in (pack, cases):
        with pytest.raises(SystemExit, match="overwrite"):
            main(["rule-audit", "aml", str(cases), "--pack", str(pack), "--out", str(target)])
    assert pack.read_bytes() == before
