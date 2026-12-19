import pytest
import yaml

from nyaya_verify import cli
from nyaya_verify.registry import PackRegistry, diff_yaml
from tests.helpers import ROOT

KYB = ROOT / "examples" / "kyb" / "kyb.yaml"


def test_publish_load_pin_and_immutability(tmp_path):
    reg = PackRegistry(tmp_path)
    d = reg.publish(KYB, "1.0")
    assert reg.versions("kyb") == ["1.0"]
    with pytest.raises(ValueError, match="immutable"):
        reg.publish(KYB, "1.0")
    reg.publish(KYB, "1.10")
    reg.publish(KYB, "1.2")
    assert reg.versions("kyb") == ["1.0", "1.2", "1.10"]       # numeric, not lexical
    assert reg.load(f"kyb@1.0#{d[:8]}").name == "kyb"
    with pytest.raises(ValueError, match="pin"):
        reg.load("kyb@1.0#deadbeef")
    (tmp_path / "kyb" / "1.0.yaml").write_text((tmp_path / "kyb" / "1.0.yaml").read_text()
                                               .replace("value: 250000", "value: 1"))
    with pytest.raises(ValueError, match="tampered"):
        reg.load("kyb@1.0")


def test_publish_rejects_lint_errors(tmp_path):
    bad = yaml.safe_load(KYB.read_text())
    bad["rules"][0]["conclusion"]["value"] = "nonsense"
    p = tmp_path / "bad.yaml"
    p.write_text(yaml.safe_dump(bad))
    with pytest.raises(ValueError, match="lint"):
        PackRegistry(tmp_path / "r").publish(p, "1")


def test_diff_reports_rule_change(tmp_path):
    new = yaml.safe_load(KYB.read_text())
    new["rules"][3]["when"]["all"][1]["value"] = 100000
    new["rules"].append({**new["rules"][1], "id": "KYB-NEW"})
    p = tmp_path / "n.yaml"
    p.write_text(yaml.safe_dump(new))
    d = diff_yaml(KYB, p)
    assert d["changed"] == ["KYB-NEWCO-TURNOVER v1"] and d["added"] == ["KYB-NEW v1"]
    assert not d["decisions_changed"]


def test_kyb_example_pack_and_walkthrough_cli(tmp_path, capsys):
    ex = ROOT / "examples" / "kyb" / "kyb.examples.yaml"
    with pytest.raises(SystemExit) as e:
        cli.main(["pack", "test", str(KYB), "--examples", str(ex)])
    assert e.value.code == 0
    cli.main(["pack", "publish", str(KYB), "--version", "1", "--registry", str(tmp_path)])
    assert "published" in capsys.readouterr().out
