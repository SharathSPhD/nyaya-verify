"""Gap fixes found by running the platform on hostile and real-world inputs."""
import copy

import pytest

from nyaya_verify.sdk import Nyaya
from tests.helpers import make


def dumps(d):
    c, g = make(d, 3)
    return c.model_dump(mode="json"), g.model_dump(mode="json")


def test_timezone_aware_inputs_do_not_crash_and_agree_with_naive():
    n = Nyaya()
    c, g = dumps("aml")
    base = n.verify("aml", c, g, adapter="json")
    c2 = copy.deepcopy(c)
    c2["decision_time"] += "Z"
    for e in c2["evidence"]:
        e["observed_at"] += "+00:00"
    assert n.verify("aml", c2, g, adapter="json").verdict == base.verdict
    c3 = copy.deepcopy(c)
    c3["decision_time"] += "+05:30"          # 05:30 local = 06:30 UTC the same day
    assert n.verify("aml", c3, g, adapter="json").verdict in {"accept", "repair", "escalate", "reject"}


def test_argument_for_another_case_is_refused():
    n = Nyaya()
    c, g = dumps("aml")
    g["case_id"] = "someone-else"
    with pytest.raises(ValueError, match="not"):
        n.verify("aml", c, g, adapter="json")
    c, g = dumps("aml")
    c["domain"] = "screening"
    with pytest.raises(ValueError, match="domain"):
        n.verify("aml", c, g, adapter="json")


def test_duplicate_evidence_ids_rejected():
    c, g = dumps("aml")
    c["evidence"].append(copy.deepcopy(c["evidence"][0]))
    with pytest.raises(ValueError, match="duplicate evidence"):
        Nyaya().verify("aml", c, g, adapter="json")
