"""Framework adapters map native agent output shapes to the same verdict as the contract JSON."""
import json

import pytest

from nyaya_verify.adapters.base import AgentOutput
from nyaya_verify.adapters.frameworks import TOOL_NAME, anthropic_tool, openai_tool
from nyaya_verify.integrations.langgraph import route_after_verification, verification_node
from nyaya_verify.sdk import Nyaya
from tests.helpers import make


@pytest.fixture
def setup():
    n = Nyaya()
    case, gold = make("aml")
    return n, case, gold.model_dump(mode="json")


def test_json_string_and_fenced(setup):
    n, case, g = setup
    assert n.verify("aml", case, json.dumps(g), adapter="json").accepted
    assert n.verify("aml", case, "here:\n```json\n" + json.dumps(g) + "\n```", adapter="json").accepted


def test_openai_tool_calls(setup):
    n, case, g = setup
    msg = {"role": "assistant", "tool_calls": [{"id": "1", "type": "function", "function": {
        "name": TOOL_NAME, "arguments": json.dumps(g)}}]}
    for payload in (msg, {"choices": [{"message": msg}]}, [{"role": "user"}, msg]):
        assert n.verify("aml", case, payload, adapter="openai-tools").accepted
    with pytest.raises(ValueError, match="no submit_argument"):
        n.verify("aml", case, {"tool_calls": []}, adapter="openai-tools")


def test_anthropic_tool_use(setup):
    n, case, g = setup
    blocks = [{"type": "text", "text": "thinking"},
              {"type": "tool_use", "id": "t", "name": TOOL_NAME, "input": g}]
    assert n.verify("aml", case, {"role": "assistant", "content": blocks},
                    adapter="anthropic-tools").accepted
    assert n.verify("aml", case, blocks, adapter="anthropic-tools").accepted


def test_langgraph_state_and_node(setup):
    n, case, g = setup
    assert n.verify("aml", case, AgentOutput(kind="s", payload={"argument": g}), "langgraph").accepted
    node = verification_node(n, "aml")
    out = node({"case": case, "argument": g})
    assert route_after_verification(out) == "accept" and out["feedback"] == ""
    g2 = dict(g, nigamana={"decision": "bogus"})
    out2 = node({"case": case, "argument": g2})
    assert out2["verdict"] != "accept"
    exhausted = node({"case": case, "argument": g2, "repairs": 2})
    assert exhausted["verdict"] in ("escalate", "reject")
    msgs = {"messages": [{"role": "assistant", "content": [{"type": "tool_use",
                                                              "name": TOOL_NAME, "input": g}]}]}
    assert n.verify("aml", case, AgentOutput(kind="s", payload=msgs), "langgraph").accepted


def test_tool_schemas_are_valid_and_carry_argument_shape():
    assert openai_tool()["function"]["parameters"]["properties"]["hetu"]
    assert anthropic_tool()["input_schema"]["required"]
