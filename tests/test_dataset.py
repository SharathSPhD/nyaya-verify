"""REQ-S3..S6: operators label by construction; controls and decoys are clean; determinism."""
from datetime import datetime
from pathlib import Path

import pytest
import yaml

from nyaya_verify.core.pack import DomainPack
from nyaya_verify.core.verifier import Verifier, VerifierConfig
from nyaya_verify.features.store import FeatureStore
from nyaya_verify.synth.dataset import GenerationReport, generate_domain, read_jsonl, write_jsonl

ROOT = Path(__file__).parents[1]
T = datetime(2026, 6, 1, 12)
CFG = yaml.safe_load((ROOT / "configs" / "experiment.yaml").read_text())
FS = FeatureStore.from_yaml(ROOT / "configs" / "features.yaml")


def gen(domain, n=12, seed=1, report=None):
    pack = DomainPack.from_yaml(ROOT / "configs" / "packs" / f"{domain}.yaml")
    return pack, generate_domain(domain, pack, FS, T, CFG["domains"][domain]["world"], n, 15,
                                 0.5, seed, report=report)


@pytest.mark.parametrize("domain", ["screening", "aml", "fraud"])
def test_every_fault_has_matched_control_and_controls_decoys_clean(domain):
    rep = GenerationReport()
    pack, items = gen(domain, report=rep)
    v = Verifier(pack, VerifierConfig())
    faults = [i for i in items if i.kind == "fault"]
    controls = {i.pair_id: i for i in items if i.kind == "control"}
    assert faults and all(f.pair_id in controls for f in faults)
    for i in items:
        if i.kind in ("control", "decoy"):
            tr = v.verify(i.case, i.argument)
            assert tr.fault_classes == set(), (i.id, i.operator, [f.message for f in tr.findings])
    assert sum(1 for i in items if i.kind == "decoy") == 15


def test_determinism(tmp_path):
    _, a = gen("aml", n=3, seed=5)
    _, b = gen("aml", n=3, seed=5)
    da = write_jsonl(a, tmp_path / "a.jsonl", {})
    db = write_jsonl(b, tmp_path / "b.jsonl", {})
    assert da == db
    back = read_jsonl(tmp_path / "a.jsonl")
    assert len(back) == len(a) and back[0].case == a[0].case
