import json
import subprocess
import sys
from pathlib import Path

import pytest

from nyaya_verify import cli
from tests.helpers import ROOT, make


def run_cli(*args):
    with pytest.raises(SystemExit) as e:
        cli.main(list(args))
    return e.value.code


def test_check_exit_codes_and_audit_cli(tmp_path, capsys):
    case, gold = make("aml")
    c, g = tmp_path / "c.json", tmp_path / "g.json"
    c.write_text(case.model_dump_json())
    g.write_text(gold.model_dump_json())
    log = tmp_path / "a.jsonl"
    assert run_cli("check", "--domain", "aml", "--case", str(c), "--output", str(g),
                   "--audit-log", str(log)) == 2      # its narrative is unread
    bad = json.loads(g.read_text())
    bad["hetu"] = bad["hetu"][1:]
    g.write_text(json.dumps(bad))
    assert run_cli("check", "--domain", "aml", "--case", str(c), "--output", str(g),
                   "--audit-log", str(log), "--explain") == 1
    capsys.readouterr()
    assert run_cli("audit", "verify", str(log)) == 0
    log.write_text(log.read_text().replace('"verdict": "escalate"', '"verdict": "reject"'))
    assert run_cli("audit", "verify", str(log)) == 1


def test_pack_commands(tmp_path, capsys):
    p = tmp_path / "kyb.yaml"
    cli.main(["pack", "new", "kyb", "--out", str(p)])
    assert run_cli("pack", "lint", str(p)) == 0
    assert run_cli("pack", "lint", str(ROOT / "configs/packs/aml.yaml"),
                   "--features", str(ROOT / "configs/features.yaml")) == 0
    cli.main(["schema", "--out", str(tmp_path / "s")])
    assert (tmp_path / "s" / "tool.openai.json").exists()
    pol = tmp_path / "policy.txt"
    pol.write_text("Escalate if risk >= 0.8")
    cli.main(["pack", "compile", str(pol), "--name", "kyb", "--out", "x", "--dry-run"])
    assert "POLICY" in capsys.readouterr().out


@pytest.mark.parametrize("domain", ["screening", "aml", "fraud"])
def test_examples_run(domain):
    r = subprocess.run([sys.executable, str(ROOT / "examples" / "run.py"), domain],
                       capture_output=True, text=True, cwd=Path(ROOT))
    assert r.returncode == 0, r.stderr
    assert "good argument      -> checked_text_unread" in r.stdout and "audit chain ok: True" in r.stdout
