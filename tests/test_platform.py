"""REQ-P3..P7: domain registry, agent/adapter ports, repair loop, facade, HTTP endpoint."""
import json
import random
import threading
import urllib.request
from datetime import datetime
from pathlib import Path

import pytest

from nyaya_verify.adapters.base import AgentOutput, get_adapter
from nyaya_verify.adapters.narrative import render_narrative
from nyaya_verify.adapters.simulated import SimulatedAgent
from nyaya_verify.platform.service import Platform, make_server
from nyaya_verify.synth.gold import build_gold
from nyaya_verify.synth.worlds import get_world

ROOT = Path(__file__).parents[1]
T = datetime(2026, 6, 1, 12)


@pytest.fixture(scope="module")
def platform():
    return Platform.from_config(ROOT / "configs" / "platform.yaml")


def world(platform, domain, seed=3):
    rng = random.Random(seed)
    wcfg = platform.config.domains[domain].world_params
    while True:
        case = get_world(domain)(rng, f"{domain}-t", platform.features, T, wcfg)
        gold = build_gold(case, platform.pack(domain))
        if gold:
            return case, gold


def test_registry_loads_all_domains_and_checks_features(platform):
    assert set(platform.domains()) >= {"screening", "aml", "fraud"}
    rep = platform.feature_reuse()
    assert "name_similarity" in rep["shared"]


def test_verify_with_native_adapter(platform):
    case, gold = world(platform, "aml")
    out = AgentOutput(kind="contract", payload=gold.model_dump(mode="json"))
    tr = platform.verify("aml", case, out, adapter="native")
    assert tr.outcome == "checked_text_unread"


def test_narrative_adapter_roundtrip(platform):
    case, gold = world(platform, "screening")
    text = render_narrative(gold)
    arg = get_adapter("narrative").to_argument(AgentOutput(kind="narrative", payload=text), case)
    assert arg.model_dump() == gold.model_dump(exclude={"narrative"}) | {"narrative": text}


def test_repair_loop_fixes_repairable_fault(platform):
    case, _ = world(platform, "fraud")
    agent = SimulatedAgent(platform.pack("fraud"), error_rates={"svarupa_asiddha": 1.0},
                           repair_success=1.0, seed=1)
    res = platform.run("fraud", agent, case, adapter="native")
    assert [a.verdict for a in res.attempts] == ["repair", "escalate"]
    assert res.final.outcome == "checked_text_unread" and res.human_escalation is True


def test_repair_loop_does_not_repair_reject(platform):
    case, _ = world(platform, "aml")
    agent = SimulatedAgent(platform.pack("aml"), error_rates={"viruddha": 1.0},
                           repair_success=1.0, seed=2)
    res = platform.run("aml", agent, case, adapter="native")
    assert len(res.attempts) == 1 and res.final.verdict == "reject"


def test_custom_adapter_by_dotted_path(platform):
    a = get_adapter("nyaya_verify.adapters.native:NativeAdapter")
    assert a.name == "native"


def test_http_endpoint(platform):
    srv = make_server(platform, "127.0.0.1", 0)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        case, gold = world(platform, "screening")
        body = json.dumps({"case": case.model_dump(mode="json"),
                           "output": {"kind": "contract", "payload": gold.model_dump(mode="json")},
                           "adapter": "native"}).encode()
        url = f"http://127.0.0.1:{srv.server_address[1]}/verify/screening"
        req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
        resp = json.loads(urllib.request.urlopen(req, timeout=5).read())
        assert resp["outcome"] == "checked_text_unread"
    finally:
        srv.shutdown()
