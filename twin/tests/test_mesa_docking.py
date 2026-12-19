"""Docking of the custom lawful-economy engine against the independent Mesa re-implementation (runs for real in CI)."""
import sys
from pathlib import Path

import numpy as np
from scipy import stats

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "validation"))
import dock  # noqa: E402
from stylised import burstiness  # noqa: E402

SEEDS = range(1, 7)


def _runs():
    out = []
    for s in SEEDS:
        w, cr, mr, *_ = dock.run_pair(s, 1500, 90)
        out.append((dock.metrics(w, cr, 90), dock.metrics(w, mr, 90), cr, mr))
    return out


def test_counts_distributions_and_stylised_facts_dock():
    runs = _runs()
    for f in dock.FORMATS:
        c = np.array([r[0]["counts"][f] for r in runs], float)
        m = np.array([r[1]["counts"][f] for r in runs], float)
        assert abs(m.sum() / c.sum() - 1) < 0.06, f
    for f in ("ACH", "cash_withdrawal"):               # large samples; D must be within the within-engine noise floor
        paired = np.mean([dock.ks(r[0]["amts"][f], r[1]["amts"][f]) for r in runs])
        noise = np.mean([dock.ks(runs[i][0]["amts"][f], runs[i + 1][0]["amts"][f]) for i in range(len(runs) - 1)])
        assert paired <= noise * 1.5, f
    od = np.mean([dock.ks(r[0]["od"], r[1]["od"]) for r in runs])
    assert od < 0.05
    # both engines reproduce the added stylised facts (bursty timing, weekday effect) and agree on them
    bc = np.mean([burstiness(r[2])[0] for r in runs])
    bm = np.mean([burstiness(r[3])[0] for r in runs])
    assert bc > 0.05 and bm > 0.05 and abs(bc - bm) < 0.03
    assert all(r[0]["wk"].std() / r[0]["wk"].mean() > 0.05 and r[1]["wk"].std() / r[1]["wk"].mean() > 0.05 for r in runs)
    assert stats.pearsonr(np.mean([r[0]["dom"] for r in runs], 0), np.mean([r[1]["dom"] for r in runs], 0)).statistic > 0.99


def test_mesa_model_is_deterministic():
    from fintwin.world import Config, build_world
    from mesa_twin import TwinModel
    w = build_world(Config(seed=2, n_persons=400, days=40))
    a = TwinModel(w, seed=5).run(40)
    b = TwinModel(w, seed=5).run(40)
    assert a == b


def test_adaptive_crime_shifts_strategy_and_beats_control():
    from validation import adaptive
    res = adaptive.main(seeds=6, out="/tmp/adaptive-test.json")
    a, c = res["summary"]["adaptive"], res["summary"]["control"]
    assert a["overall_detect"] < c["overall_detect"]
    assert a["target_share_after"] < a["target_share_before"] / 2      # organisations leave the pattern the monitor started targeting
