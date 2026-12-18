"""REQ-S3: a seeded fault must be a real fault by construction, judged by the world's semantics
(record resolution, search adequacy), never by the verifier under test."""
import random
from datetime import timedelta
from pathlib import Path

import pytest

from nyaya_verify.core.facts import resolve_record
from nyaya_verify.core.pack import DomainPack
from nyaya_verify.synth.faults import OPERATORS
from tests.test_dataset import CFG, FS, T
from nyaya_verify.synth.dataset import _worlds
from nyaya_verify.synth.dataset import GenerationReport

ROOT = Path(__file__).parents[1]
DOMAINS = ["screening", "aml", "fraud"]


def golds(domain, n=150, seed=3):
    pack = DomainPack.from_yaml(ROOT / "configs" / "packs" / f"{domain}.yaml")
    rng = random.Random(seed)
    it = _worlds(domain, pack, FS, T, CFG["domains"][domain]["world"], rng, GenerationReport())
    return pack, rng, [next(it) for _ in range(n)]


def _inadequate(s, req, t):
    return (not set(req.sources) <= set(s.sources) or s.variants_checked < req.min_variants
            or s.window_from > t - timedelta(days=req.window_days))


@pytest.mark.parametrize("domain", DOMAINS)
def test_contradicted_absence_makes_the_absent_thing_present_on_record(domain):
    pack, rng, worlds = golds(domain)
    fn = OPERATORS["contradicted_absence"][2]
    applied = 0
    for case, gold in worlds:
        out = fn(case, gold, pack, rng)
        if out is None:
            continue
        applied += 1
        c2, a2, _ = out
        rec = resolve_record(c2, pack)
        subj = a2.pratijna.subject
        assert any(rec.value(a.subject or subj, a.pratiyogin) for a in a2.absence_claims)
    assert applied


@pytest.mark.parametrize("domain", DOMAINS)
def test_narrow_search_always_makes_some_claimed_search_inadequate(domain):
    pack, rng, worlds = golds(domain)
    fn = OPERATORS["narrow_search"][2]
    applied = 0
    for case, gold in worlds:
        out = fn(case, gold, pack, rng)
        if out is None:
            continue
        applied += 1
        c2, a2, _ = out
        assert any(_inadequate(c2.search_by_id(a.search_ref),
                               pack.absence_requirements[a.pratiyogin], c2.decision_time)
                   for a in a2.absence_claims)
    assert applied
