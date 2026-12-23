"""Plugin ecosystem: entry-point discovery for adapters, detectors, packs and sinks."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from nyaya_verify.plugins import PLUGIN_API, discover, load_plugins
from nyaya_verify.sdk import Nyaya

EX = Path(__file__).parents[1] / "examples" / "aml"


@pytest.fixture
def case_aml_good():
    from nyaya_verify.core.model import Argument, Case
    return (Case.model_validate_json((EX / "case.json").read_text()),
            Argument.model_validate_json((EX / "argument_good.json").read_text()))


def ep(group, name, obj):
    return SimpleNamespace(group=group, name=name, load=lambda: obj)


def bad_ep(group, name):
    def boom():
        raise ImportError("missing dep")
    return SimpleNamespace(group=group, name=name, load=boom)


class MyAdapter:
    name = "my-fw"
    api_version = PLUGIN_API

    def to_argument(self, output, case):
        from nyaya_verify.core.model import Argument
        return Argument.model_validate({**output.payload, "case_id": case.id})


class FutureAdapter(MyAdapter):
    name = "future"
    api_version = PLUGIN_API + 1


def test_adapter_plugin_registered_and_usable(case_aml_good):
    case, arg = case_aml_good
    n = Nyaya()
    rep = load_plugins(n, entry_points=[ep("nyaya_verify.adapters", "my-fw", MyAdapter)])
    assert rep.loaded == ["nyaya_verify.adapters:my-fw"]
    v = n.verify("aml", case, {"kind": "x", "payload": arg.model_dump(mode="json")}, adapter="my-fw")
    assert v.outcome == "checked_text_unread"


def test_broken_and_incompatible_plugins_are_isolated():
    rep = load_plugins(Nyaya(), entry_points=[
        bad_ep("nyaya_verify.adapters", "broken"),
        ep("nyaya_verify.adapters", "future", FutureAdapter),
        ep("nyaya_verify.adapters", "ok", MyAdapter)])
    assert rep.loaded == ["nyaya_verify.adapters:ok"]
    assert {e.name for e in rep.errors} == {"broken", "future"}


def test_pack_plugin_adds_domain():
    from nyaya_verify.builtin import load_builtin
    n = Nyaya(packs={})
    load_plugins(n, entry_points=[ep("nyaya_verify.packs", "kyb2", lambda: load_builtin("aml"))])
    assert "kyb2" in n.domains()


def test_sink_plugin_receives_every_verification(case_aml_good):
    case, arg = case_aml_good
    seen = []
    n = Nyaya()
    load_plugins(n, entry_points=[ep("nyaya_verify.sinks", "mem", lambda: seen.append)])
    n.verify_argument("aml", case, arg)
    assert len(seen) == 1 and seen[0].outcome == "checked_text_unread"


def test_detector_plugin_registers():
    from nyaya_verify.core.detectors.base import registered

    class D:
        name = "plugin-demo-detector"
        api_version = PLUGIN_API

        def detect(self, ctx):
            return []
    load_plugins(Nyaya(), entry_points=[ep("nyaya_verify.detectors", D.name, D)])
    assert "plugin-demo-detector" in registered()


def test_discover_with_no_plugins_installed_is_empty():
    assert isinstance(discover(), list)


def test_dataset_connector_plugin_feeds_cases(tmp_path):
    from nyaya_verify.datasets import JsonlDataset
    f = tmp_path / "d.jsonl"
    case = json.loads((EX / "case.json").read_text())
    f.write_text(json.dumps({"case": case, "gold": {"decision": "file_sar"}}) + "\n")
    n = Nyaya()
    load_plugins(n, entry_points=[ep("nyaya_verify.datasets", "mine", lambda: JsonlDataset(f, "mine"))])
    items = list(n.dataset("mine").cases(domain="aml"))
    assert n.datasets() == ["mine"] and items[0].gold["decision"] == "file_sar"
    assert list(n.dataset("mine").cases(domain="fraud")) == []
