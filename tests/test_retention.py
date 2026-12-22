"""Erasure by destroying a key: the chain still verifies, and nothing goes without a rule, an end date and `apply`."""
import json
import os
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

pytest.importorskip("cryptography")

from nyaya_verify.audit import AuditLog, render_markdown, verify_chain  # noqa: E402
from nyaya_verify.retention import ERASED, Vault, add_years, event, load_policy  # noqa: E402

EU = {"eu": {"years": 5, "basis": "test"}}
ROOT = Path(__file__).parents[1]


def body(case_id, subject=None, name="Maryam Al-Kaabi"):
    b = {"recorded_at": "2026-01-01T00:00:00+00:00", "case_id": case_id, "domain": "screening", "verdict": "accept",
         "thesis": {"subject": name, "predicate": "identity", "value": "match"}, "findings": [],
         "evidence_cited": ["passport-" + name], "case_digest": "d"}
    return {**b, "subject_ref": subject} if subject else b


@pytest.fixture
def log(tmp_path):
    return AuditLog(tmp_path / "a.jsonl", key="k", vault=Vault(tmp_path / "keys"))


def test_the_chain_holds_no_personal_text_and_reads_back(log):
    rec = log.append(body("ACC-99812", "cust-1"))
    raw = log.path.read_text()
    assert not any(s in raw for s in ("ACC-99812", "Maryam", "passport", "cust-1"))
    assert rec["case_id"] == "ACC-99812" and log.find("ACC-99812")[0]["thesis"]["subject"] == "Maryam Al-Kaabi"
    assert log.verify_chain().ok


def test_erasure_keeps_the_chain_and_checkpoints_valid(log):
    log.append(body("c1", "cust-1"))
    log.append(body("c2", "cust-2", "John Smith"))
    head, before = log.verify_chain().head, log.path.read_bytes()
    log.vault.end(date(2019, 1, 1), "relationship_end", "eu", subject="cust-1")
    assert len(log.vault.purge(EU)) == 1 and not log.find("c1")[0].get("erased")     # the default only lists
    assert len(log.vault.purge(EU, apply=True)) == 1
    assert log.path.read_bytes() == before and log.verify_chain(head).ok
    gone, kept = log.find("c1")[0], log.find("c2")[0]
    assert gone["erased"] and gone["thesis"]["subject"] == ERASED and gone["evidence_cited"] == []
    assert kept["thesis"]["subject"] == "John Smith"
    assert "Maryam" not in render_markdown({**gone, "risk_tier": "low", "decision_time": "t", "agent_decision": "x",
                                           "pack": {"name": "p", "digest": "d"}, "config_hash": "c", "engine_version": "1",
                                           "schema_version": "1", "argument_digest": "d", "rules_cited": []})
    assert verify_chain(log.read_raw(), "k").ok


def test_the_destroyed_key_is_not_left_in_the_store(log):
    log.append(body("c1", "cust-1"))
    import sqlite3
    key = sqlite3.connect(log.vault.path).execute("SELECT key FROM subjects").fetchone()[0]
    log.vault.end(date(2019, 1, 1), "refusal", "eu", subject="cust-1")
    log.vault.purge(EU, apply=True)
    assert key not in log.vault.path.read_bytes()


@pytest.mark.parametrize("why, policy, ended", [("no policy", {}, date(2019, 1, 1)),
                                                ("unknown jurisdiction", {"uk": EU["eu"]}, date(2019, 1, 1)),
                                                ("period not over", EU, date.today() - timedelta(days=30)),
                                                ("no end date", EU, None)])
def test_nothing_is_due_without_a_rule_an_end_and_time(log, why, policy, ended):
    log.append(body("c1", "cust-1"))
    if ended:
        log.vault.end(ended, "relationship_end", "eu", subject="cust-1")
    assert log.vault.purge(policy, apply=True) == [], why


def test_a_hold_blocks_until_released_or_expired(log):
    log.append(body("c1", "cust-1"))
    log.vault.end(date(2019, 1, 1), "relationship_end", "eu", subject="cust-1")
    _, hold = log.vault.hold("authority request", subject="cust-1")
    assert log.vault.purge(EU) == []
    assert [h["hold"] for h in log.vault.open_holds()] == [hold]
    log.vault.release(hold)
    assert len(log.vault.purge(EU)) == 1
    log.vault.hold("extension", date(2031, 1, 1), subject="cust-1")
    assert log.vault.purge(EU, today=date(2030, 12, 31)) == [] and len(log.vault.purge(EU, today=date(2031, 1, 2))) == 1


def test_later_activity_blocks_erasure_and_an_approval_joins_its_case(log):
    log.append(body("c1", "cust-1"))
    log.vault.end(date(2019, 1, 1), "relationship_end", "eu", subject="cust-1")
    log.append({"kind": "human_approval", "case_id": "c1", "reason": "seen passport of Maryam"})   # no subject_ref
    assert log.vault.purge(EU) == []
    log.vault.end(date(2019, 1, 1), "relationship_end", "eu", subject="cust-1")
    log.vault.purge(EU, apply=True)
    assert [r["erased"] for r in log.find("c1")] == [True, True]


def test_policy_needs_a_basis_and_has_no_built_in_period(tmp_path, monkeypatch):
    monkeypatch.delenv("NYAYA_RETENTION_POLICY", raising=False)
    assert load_policy() == {}
    bad = tmp_path / "p.json"
    bad.write_text('{"jurisdictions": {"ae": {"years": 5}}}')
    with pytest.raises(ValueError, match="basis"):
        load_policy(bad)
    assert add_years(date(2024, 2, 29), 5) == date(2029, 3, 1)


def test_cli_purge_lists_by_default_and_records_what_it_does(log, tmp_path):
    log.append(body("c1", "cust-1"))
    policy = tmp_path / "p.json"
    policy.write_text(json.dumps({"jurisdictions": EU}))

    def run(*args):
        r = subprocess.run([sys.executable, "-m", "nyaya_verify.cli", "retention", args[0], str(log.path), "--dir",
                            str(log.vault.dir), *args[1:]], capture_output=True, text=True, timeout=60,
                           env={**os.environ, "PYTHONPATH": str(ROOT / "src"), "NYAYA_AUDIT_KEY": "k"})
        assert r.returncode == 0, r.stderr
        return r.stdout

    run("end", "--subject", "cust-1", "--date", "2019-01-01", "--trigger", "relationship_end", "--jurisdiction", "eu",
        "--actor", "mlro")
    assert json.loads(run("purge", "--policy", str(policy)))["applied"] is False and not log.find("c1")[0].get("erased")
    run("purge", "--policy", str(policy), "--apply", "--actor", "mlro")
    assert log.find("c1")[0]["erased"] and log.verify_chain().ok
    assert [r["kind"] for r in log.read() if "kind" in r] == ["retention_end", "retention_erasure"]
    assert "cust-1" not in log.path.read_text() and event("x", "a")["kind"] == "retention_x"


def end_old(vault, **target):
    return vault.end(date(2019, 1, 1), "relationship_end", "eu", **target)


@pytest.mark.parametrize("ref", ["VICTIM", "case:VICTIM", "casesubject:VICTIM"])
def test_a_callers_subject_ref_cannot_take_over_a_hold_or_an_erasure(log, ref):
    """Issue 570: a later, unrelated case names its subject after the victim's case id."""
    log.append(body("VICTIM"))
    end_old(log.vault, case_id="VICTIM")
    log.append(body("other", ref, "Mallory"))
    log.vault.hold("authority request", case_id="VICTIM")
    log.vault.purge(EU, apply=True)
    assert not log.find("VICTIM")[0].get("erased")


def test_a_case_keeps_one_key_and_a_hold_on_a_later_named_subject_holds_it(log):
    log.append(body("c1"))
    log.append(body("c1", "S1"))
    log.append(body("c2", "S1"))
    with pytest.raises(ValueError, match="names a subject"):
        end_old(log.vault, case_id="c1")
    end_old(log.vault, subject="S1")
    log.vault.hold("proceedings", subject="S1")
    assert log.vault.purge(EU, apply=True) == []
    log.vault.release(1)
    log.vault.purge(EU, apply=True)
    assert all(r["erased"] for r in log.find("c2"))
    assert not any(r.get("erased") for r in log.find("c1"))      # first recorded without the subject: kept


def test_one_case_of_a_subject_cannot_end_the_whole_subject(log):
    log.append(body("c1", "S1"))
    log.append(body("c2", "S1"))
    with pytest.raises(ValueError, match="belongs to a subject"):
        end_old(log.vault, case_id="c1")


def test_a_later_shorter_end_does_not_cut_the_period_unless_withdrawn(log):
    log.append(body("c1", "S1"))
    policy = {**EU, "short": {"years": 1, "basis": "test"}}
    log.vault.end(date.today() - timedelta(days=30), "relationship_end", "eu", subject="S1")
    log.vault.end(date.today() - timedelta(days=500), "occasional_transaction", "short", subject="S1")
    assert log.vault.purge(policy) == []
    log.vault.withdraw(subject="S1")
    log.vault.end(date.today() - timedelta(days=500), "occasional_transaction", "short", subject="S1")
    assert len(log.vault.purge(policy)) == 1


def test_a_record_with_an_empty_case_id_is_sealed_too(log):
    rec = log.append({"kind": "claims_check", "case_id": None, "findings": {"flag": [["x", "account ACC-1"]]}})
    assert "ACC-1" not in log.path.read_text() and rec["case_id"].startswith("uncased-")


@pytest.mark.parametrize("first", [None, "other"])
def test_a_subject_named_after_the_first_record_of_a_case_counts_as_new_activity(log, first):
    log.append(body("old", "cust-1"))
    log.append(body("new", first) if first else body("new"))
    log.vault.end(date(2019, 1, 1), "relationship_end", "eu", subject="cust-1")
    assert len(log.vault.purge(EU)) == 1
    log.append(body("new", "cust-1"))
    assert log.vault.purge(EU) == []


def test_concurrent_first_records_of_a_subject_all_stay_readable(tmp_path):
    """Writers for a new subject must agree on one key; with two, the records sealed under the loser are lost."""
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    vaults = [Vault(tmp_path / "keys") for _ in range(8)]           # one connection each, as separate processes have
    with ThreadPoolExecutor(8) as pool:
        for round_ in range(25):
            gate = Barrier(8)

            def write(v, subject=f"new-{round_}", gate=gate):
                gate.wait()
                return v.seal(body("c", subject))

            sealed = list(pool.map(write, vaults))
            assert not any(vaults[0].open(r).get("erased") for r in sealed), f"round {round_}"


def test_a_case_that_later_names_a_subject_cannot_be_ended_as_a_case(log):
    log.append(body("c1"))
    log.append(body("c1", "cust-1"))
    with pytest.raises(ValueError, match="names a subject"):
        log.vault.end(date(2019, 1, 1), "relationship_end", "eu", case_id="c1")
    assert log.vault.purge(EU) == []


def test_purge_lists_the_cases_it_can_never_erase(log, tmp_path, capsys):
    from nyaya_verify.cli import main

    log.append(body("c1"))
    log.append(body("c1", "cust-1"))
    log.append(body("c2", "cust-1"))
    log.append(body("c3"))
    assert log.vault.never_erasable() == [log.vault.case_ref("c1")]
    policy = tmp_path / "p.json"
    policy.write_text(json.dumps({"jurisdictions": EU}))
    main(["retention", "purge", str(log.path), "--dir", str(log.vault.dir), "--policy", str(policy)])
    assert [c["case_id"] for c in json.loads(capsys.readouterr().out)["never_erasable"]] == ["c1"]


def test_an_approval_recorded_first_is_filed_under_its_subject(log):
    from nyaya_verify.gate import ActionGate

    log.append(body("k1", "cust-9"))
    gate = ActionGate(b"k" * 32, audit_log=log, unverified_approvers=True)
    gate._record({"case_id": "k2", "domain": "fraud", "decision": "block", "jti": "j", "case_digest": "c",
                  "argument_digest": "a", "subject_ref": "cust-9"}, "human_approval", "ok", None, False)
    assert log.read_raw()[-1]["subject_key"] == log.read_raw()[0]["subject_key"]
    assert log.vault.never_erasable() == []
