"""Round 3: avacchedaka (scope_mismatch) and paksata (no_doubt_to_resolve)."""
import json
from pathlib import Path

import pytest

import sys
sys.path.insert(0, str(Path(__file__).parents[1] / "experiments"))
import certify as C  # noqa: E402
from nyaya_verify.core.verifier import Verifier  # noqa: E402

DEV = sorted(Path(__file__).parents[1].joinpath("templates/dev").glob("*.json"))[:12]


def items_for(path, k=3):
    spec = C.TemplateSpec.model_validate({k_: v for k_, v in json.loads(path.read_text()).items() if not k_.startswith("_")})
    pack, items, _ = C.build(spec, k, 4, 7)
    return pack, items


@pytest.mark.parametrize("path", DEV)
def test_new_faults_flagged_and_clean_items_not(path):
    pack, items = items_for(path)
    v = Verifier(pack)
    for it in items:
        r = v.verify(it.case, it.argument)
        if it.kind == "fault" and it.operator in ("scope_shift", "needless_escalation"):
            assert any(f.hetvabhasa == it.hetvabhasa for f in r.findings), (it.id, it.operator)
        elif it.kind != "fault":
            assert not {f.hetvabhasa for f in r.findings if f.hetvabhasa}, it.id


def test_unstated_scope_is_not_a_mismatch():
    from nyaya_verify.core.detectors.asiddha import _scope_gap

    class Ctx:  # minimal stand-in
        class pack:  # noqa: N801
            attr_scopes = {"a_30d": {"window_days": 30}}
    class Ev: scope = {}
    assert _scope_gap(Ctx, "a_30d", Ev) is None
    Ev.scope = {"window_days": 90}
    assert _scope_gap(Ctx, "a_30d", Ev) == {"window_days": 30}
