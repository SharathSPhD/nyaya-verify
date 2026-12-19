"""The oracle must not share record-resolution code with the verifier, and must agree with it."""
import ast
import random
from pathlib import Path

import pytest

from nyaya_verify.core.facts import resolve_record
from nyaya_verify.evaluation import oracle as O
from nyaya_verify.synth.faults import OPERATORS
from tests.test_operators import DOMAINS, golds

SRC = Path(O.__file__)


def test_oracle_imports_no_verifier_logic():
    mods = set()
    for n in ast.walk(ast.parse(SRC.read_text())):
        if isinstance(n, ast.ImportFrom):
            mods.add((n.module or "").split(".")[-1])
        if isinstance(n, ast.Import):
            mods.update(a.name.split(".")[-1] for a in n.names)
    assert not mods & {"facts", "rules", "detectors", "verifier", "context"}, mods


@pytest.mark.parametrize("domain", DOMAINS)
def test_oracle_resolution_matches_verifier_on_worlds_and_mutants(domain):
    pack, rng, worlds = golds(domain, n=120, seed=11)
    cases = [c for c, _ in worlds]
    for case, gold in worlds:                               # also mutated records from every operator
        for name, (_, _, fn) in OPERATORS.items():
            out = fn(case, gold, pack, random.Random(5))
            if out is not None:
                cases.append(out[0])
    assert len(cases) > 150
    for case in cases:
        rec = resolve_record(case, pack)
        record, sublated = O.resolve(case, pack)
        assert {k: v[0] for k, v in record.items()} == {k: e.value for k, e in rec.facts.items()}
        assert {k: v[1] for k, v in record.items()} == {k: e.evidence_id for k, e in rec.facts.items()}
        assert {k: sorted(map(str, v)) for k, v in sublated.items()} == \
               {k: sorted(str(e.value) for e in v) for k, v in rec.sublations.items()}


@pytest.mark.parametrize("domain", DOMAINS)
def test_oracle_calls_gold_arguments_clean(domain):
    pack, _, worlds = golds(domain, n=100, seed=12)
    assert all(O.oracle(c, g, pack) == set() for c, g in worlds)


CASE_RECORD = ("badhita", "kalatita", "satpratipaksha", "anupalabdhi")
# adversarial and pivot-round operators postdate the case-record oracle and are argument-level: the oracle does not model them
ARGUMENT_LEVEL = {"negative_without_search", "false_rebuttal_ground", "empty_argument", "reasons_without_rule", "decoy_citation", "junk_rebuttal", "tied_evidence"}


@pytest.mark.parametrize("domain", DOMAINS)
def test_oracle_confirms_every_seeded_case_record_fault(domain):
    pack, _, worlds = golds(domain, n=60, seed=21)
    n = 0
    for case, gold in worlds:
        for name, (hv, _, fn) in OPERATORS.items():
            if name in ARGUMENT_LEVEL:
                continue
            out = fn(case, gold, pack, random.Random(1))
            if out is not None and out[2].hetvabhasa in CASE_RECORD:
                n += 1
                assert out[2].hetvabhasa in O.oracle(out[0], out[1], pack), name
    assert n > 100
