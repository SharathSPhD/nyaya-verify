import pytest

from nyaya_verify.builtin import builtin_names, load_builtin
from nyaya_verify.core.pack import DomainPack
from nyaya_verify.packtools import (compile_policy, has_errors, lint_pack, run_examples,
                                    scaffold_pack)
import yaml
from tests.helpers import make


@pytest.mark.parametrize("name", ["screening", "aml", "fraud"])
def test_builtin_packs_lint_clean(name):
    assert name in builtin_names()
    assert not has_errors(lint_pack(load_builtin(name)))


def test_scaffold_is_valid_and_clean():
    p = DomainPack.model_validate(yaml.safe_load(scaffold_pack("kyb")))
    assert not has_errors(lint_pack(p))


def _mut(**kw):
    d = yaml.safe_load(scaffold_pack("x"))
    d.update(kw)
    return DomainPack.model_validate(d)


def test_lint_catches_authoring_errors():
    d = yaml.safe_load(scaffold_pack("x"))
    d["rules"][0]["conclusion"]["value"] = "typo"
    d["rules"].append(dict(d["rules"][1]))                       # duplicate id+version
    d["decisions"] = {"risk": {"high_risk": "a"}}                # low_risk uncovered
    d["rules"][1]["effective_to"] = "2019-01-01"                 # inverted window
    codes = {i.code for i in lint_pack(DomainPack.model_validate(d))}
    assert {"rule-unknown-value", "rule-duplicate", "decision-missing", "window-inverted"} <= codes


def test_lint_feature_catalogue_and_overlap():
    p = _mut()
    assert any(i.code == "feature-unknown" for i in lint_pack(p, {"other"}))
    d = yaml.safe_load(scaffold_pack("x"))
    r2 = dict(d["rules"][0], version=2)
    d["rules"].append(r2)
    assert any(i.code == "versions-overlap" for i in lint_pack(DomainPack.model_validate(d)))


def test_run_examples_pass_and_fail():
    pack = load_builtin("aml")
    case, gold = make("aml")
    ex = [{"name": "ok", "case": case.model_dump(mode="json"),
           "argument": gold.model_dump(mode="json"), "expect": {"verdict": "accept"}},
          {"name": "wrong", "case": case.model_dump(mode="json"),
           "argument": gold.model_dump(mode="json"), "expect": {"verdict": "reject"}}]
    fails = run_examples(pack, ex)
    assert len(fails) == 1 and fails[0].startswith("wrong")


def test_compile_policy_with_fake_llm_and_bad_output():
    good = "```yaml\n" + scaffold_pack("kyb") + "```"
    pack, issues, raw = compile_policy("Escalate when risk score >= 0.8", "kyb", lambda p: good)
    assert pack.name == "kyb" and not has_errors(issues) and "risk_score" in raw
    with pytest.raises(ValueError):
        compile_policy("x", "kyb", lambda p: "not a pack: [")


def test_compile_cli_failure_is_clean_exit(tmp_path, capsys):
    from nyaya_verify import cli
    pol = tmp_path / "p.txt"
    pol.write_text("policy")
    with pytest.raises(SystemExit) as e:
        cli.main(["pack", "compile", str(pol), "--name", "x", "--out", str(tmp_path / "o"),
                  "--llm-cmd", "false"])
    assert e.value.code == 2 and "compile failed" in capsys.readouterr().err
