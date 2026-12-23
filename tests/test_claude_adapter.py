"""Claude copilot and extractor, with the LLM call stubbed (no network in tests)."""
import json
import random
from datetime import datetime
from pathlib import Path

from nyaya_verify.adapters.base import AgentOutput
from nyaya_verify.adapters.claude import (
    ClaudeBackend,
    ClaudeCopilot,
    extract_json,
)
from nyaya_verify.platform.service import Platform
from nyaya_verify.synth.gold import build_gold
from nyaya_verify.synth.worlds import get_world

ROOT = Path(__file__).parents[1]


def _world(p, domain):
    rng = random.Random(11)
    while True:
        c = get_world(domain)(rng, "x", p.features, datetime(2026, 6, 1, 12),
                              p.config.domains[domain].world_params)
        g = build_gold(c, p.pack(domain))
        if g:
            return c, g


def test_extract_json_tolerates_prose():
    assert extract_json('Sure.\n```json\n{"a": 1}\n```') == {"a": 1}


def test_copilot_runs_through_platform_with_repair(monkeypatch):
    p = Platform.from_config(ROOT / "configs" / "platform.yaml")
    case, gold = _world(p, "aml")
    bad = gold.model_dump(mode="json")
    bad["hetu"][0]["evidence_refs"] = ["E-made-up"]
    replies = iter([json.dumps(bad), "Fixed:\n" + json.dumps(gold.model_dump(mode="json"))])
    seen = []

    def fake(self, system, messages):
        seen.append(messages[-1]["content"])
        return next(replies)
    monkeypatch.setattr(ClaudeBackend, "complete", fake)
    res = p.run("aml", ClaudeCopilot(p.pack("aml")), case)
    assert [a.verdict for a in res.attempts] == ["repair", "escalate"]
    assert "svarupa_asiddha" in seen[1]          # typed feedback reached the copilot


def test_extractor_adapter(monkeypatch):
    p = Platform.from_config(ROOT / "configs" / "platform.yaml")
    case, gold = _world(p, "fraud")
    monkeypatch.setattr(ClaudeBackend, "complete",
                        lambda self, s, m: json.dumps(gold.model_dump(mode="json")))
    tr = p.verify("fraud", case, AgentOutput(kind="narrative", payload="free text"),
                  adapter="claude-extractor")
    assert tr.outcome == "checked_text_unread"
