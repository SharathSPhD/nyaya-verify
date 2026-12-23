"""REQ-S1, REQ-S2, REQ-D12: worlds are realistic enough to be decidable; gold is always clean."""
import random
from collections import Counter
from datetime import datetime
from pathlib import Path

import pytest
import yaml

from nyaya_verify.core.pack import DomainPack
from nyaya_verify.core.verifier import Verifier, VerifierConfig
from nyaya_verify.features.store import FeatureStore
from nyaya_verify.synth.gold import build_gold
from nyaya_verify.synth.worlds import get_world

ROOT = Path(__file__).parents[1]
T = datetime(2026, 6, 1, 12)
CFG = yaml.safe_load((ROOT / "configs" / "experiment.yaml").read_text())


@pytest.fixture(scope="module")
def fs():
    return FeatureStore.from_yaml(ROOT / "configs" / "features.yaml")


@pytest.mark.parametrize("domain", ["screening", "aml", "fraud"])
def test_pack_uses_only_catalogue_features(fs, domain):
    pack = DomainPack.from_yaml(ROOT / "configs" / "packs" / f"{domain}.yaml")
    assert fs.unknown_features(pack) == []


@pytest.mark.parametrize("domain", ["screening", "aml", "fraud"])
def test_gold_clean_and_decidable(fs, domain):
    pack = DomainPack.from_yaml(ROOT / "configs" / "packs" / f"{domain}.yaml")
    v = Verifier(pack, VerifierConfig())
    rng = random.Random(7)
    wcfg = CFG["domains"][domain]["world"]
    decided, theses = 0, Counter()
    for i in range(300):
        case = get_world(domain)(rng, f"{domain}-{i}", fs, T, wcfg)
        gold = build_gold(case, pack)
        if gold is None:
            continue
        decided += 1
        theses[gold.pratijna.value] += 1
        tr = v.verify(case, gold)
        assert tr.fault_classes == set(), (case.meta, [f.message for f in tr.findings])
    # >= 80% of worlds decidable. Screening is lower: a conflicting date clears only with another national ID number, or a
    # different nationality and dates far apart, so most other look-alikes go to a person. An equal ID number over a
    # conflicting date of birth goes to a person too (137 of 300 decided here).
    assert decided >= (130 if domain == "screening" else 240), decided
    least = 20 if domain == "screening" else 30       # few screening worlds hold what a clear now needs
    assert len(theses) == 2 and min(theses.values()) >= least, theses   # both outcomes represented
