"""Adversarial-review reproductions. Each test documents a finding (see GitHub issues labelled `review`).
xfail(strict=True) = the finding is still open; when it is fixed the test XPASSes and CI forces removing the marker."""
import csv
import math
import operator
from collections import defaultdict
from pathlib import Path
from statistics import NormalDist

import pytest
import yaml

from nyaya_verify.features.graph import flow_facts

ROOT = Path(__file__).parents[2]
OPS = {"ge": operator.ge, "le": operator.le, "eq": operator.eq, "gt": operator.gt, "lt": operator.lt}


def _decide(f, rules):
    return [r for r in rules if all(c[0] in f and OPS[c[1]](f[c[0]], c[2]) for c in r["when"])]


@pytest.mark.xfail(strict=True, reason="REVIEW: graph rules evaluated only on gold-isolated schemes (scheme_id); "
                   "unisolated benign activity is flagged at a high rate")
def test_graph_rules_do_not_fire_on_unisolated_background():
    rules = yaml.safe_load((ROOT / "configs/rulesets/aml_graph_rules.yaml").read_text())["rules"]
    rows = list(csv.DictReader((ROOT / "twin/releases/v0.1-tiny/aml/transactions.csv").open()))
    by = defaultdict(list)
    for r in rows:
        if not r["scheme_id"]:                       # lawful background only, no gold isolation
            by[r["src_account"]].append(r)
            by[r["dst_account"]].append(r)
    flagged = n = 0
    for a in sorted(by, key=lambda a: -len(by[a]))[:300]:
        rs = sorted(by[a], key=lambda r: r["ts"])
        for i in range(0, max(1, len(rs) - 5), 6):
            w = rs[i:i + 6]
            if len(w) >= 4:
                n += 1
                flagged += bool(_decide(flow_facts(w), rules))
    assert n > 500
    assert flagged / n < 0.05, f"{flagged}/{n} lawful windows flagged"


def test_twin_gini_calibration_is_tautological():
    """fintwin calibrate check 'income_gini' compares output to the very Gini that parameterises the sampler
    (world.py: sigma = gini_to_sigma(j.gini)). Passing it is guaranteed by the closed form, not evidence."""
    pytest.importorskip("fintwin", reason="twin package not installed")
    from fintwin.geo import gini_to_sigma
    for g in (25, 33, 41, 55, 63):
        sigma = gini_to_sigma(g)
        implied = 2 * NormalDist().cdf(sigma / math.sqrt(2)) - 1
        assert abs(implied - g / 100) < 1e-9
