"""A yes/no field sent as text must not be read: `bool("false")` is True."""
from datetime import datetime

import pytest

from nyaya_verify.builtin import builtin_features
from nyaya_verify.features.transforms import get_transform
from nyaya_verify.intake import build_case

T = datetime(2026, 6, 1)
EVENT = {"attr": "customer_confirmed"}


@pytest.mark.parametrize(("value", "read"), [(True, True), (False, False), (1, True), (0, False), (None, False)])
def test_yes_and_no_are_read(value, read):
    assert get_transform("event_flag")({"event": {"customer_confirmed": value}}, None, EVENT, T) is read
    assert get_transform("flag")({"sof_documented": value}, None, {"attr": "sof_documented"}, T) is read


@pytest.mark.parametrize("value", ["false", "0", "no", "true", "", 2, [], {}])
def test_anything_else_is_refused(value):
    with pytest.raises(ValueError):
        get_transform("event_flag")({"event": {"customer_confirmed": value}}, None, EVENT, T)
    with pytest.raises(ValueError):
        get_transform("flag")({"sof_documented": value}, None, {"attr": "sof_documented"}, T)


def test_a_list_field_sent_as_text_is_refused():
    with pytest.raises(ValueError):
        get_transform("count_positive")({"media_hits": "none"}, None, {"attr": "media_hits"}, T)


def test_a_record_with_text_for_no_says_the_fact_was_not_read():
    case, left_out = build_case({"id": "c", "domain": "aml", "decision_time": T.isoformat(),
                                 "entities": [{"id": "A", "kind": "account", "attributes": {"sof_documented": "false"}}],
                                 "meta": {"subject": "A", "predicate": "suspicion"}}, builtin_features())
    assert not any("documented_source_of_funds" in e.facts for e in case.evidence)
    assert any(x.startswith("documented_source_of_funds: a field could not be read") for x in left_out)
