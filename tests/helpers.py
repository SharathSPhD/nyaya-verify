"""Shared builders for platform-hardening tests: a world-generated case with its gold argument."""
import random
from datetime import datetime
from pathlib import Path

from nyaya_verify.platform.service import Platform
from nyaya_verify.synth.gold import build_gold, require_decider, undecided
from nyaya_verify.synth.worlds import get_world

ROOT = Path(__file__).parents[1]
T = datetime(2026, 6, 1, 12)
_PLAT = None


def plat():
    global _PLAT
    _PLAT = _PLAT or Platform.from_config(ROOT / "configs" / "platform.yaml")
    return _PLAT


def make(domain="aml", seed=3):
    p = plat()
    rng = random.Random(seed)
    wcfg = p.config.domains[domain].world_params
    require_decider(p.pack(domain))
    misses = 0
    while True:
        case = get_world(domain)(rng, f"{domain}-h{seed}", p.features, T, wcfg)
        gold = build_gold(case, p.pack(domain))
        if gold:
            return case, gold
        misses = undecided(p.pack(domain), misses)


def wrong_decision(arg, pack, domain_decision="__bogus__"):
    bad = arg.model_copy(deep=True)
    bad.nigamana.decision = domain_decision
    return bad
