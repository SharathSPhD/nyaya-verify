"""REQ-E2: statistics helpers against known values."""
import pytest

from nyaya_verify.evaluation.stats import (bootstrap_diff_ci, mcnemar_exact, n_for_halfwidth,
                                           wilson)


def test_wilson_known():
    lo, hi = wilson(81, 263)
    assert lo == pytest.approx(0.2553, abs=1e-3) and hi == pytest.approx(0.3662, abs=1e-3)
    assert wilson(0, 0) == (0.0, 1.0)
    lo, hi = wilson(400, 400)
    assert hi == pytest.approx(1.0) and lo > 0.99


def test_mcnemar_exact():
    assert mcnemar_exact(0, 0) == 1.0
    assert mcnemar_exact(10, 0) == pytest.approx(2 * 0.5 ** 10)
    assert mcnemar_exact(5, 5) == 1.0


def test_sample_size_for_halfwidth():
    n = n_for_halfwidth(0.98, 0.015)
    assert 300 < n < 400


def test_bootstrap_ci_contains_true_diff():
    a = [1] * 90 + [0] * 10
    b = [1] * 60 + [0] * 40
    lo, hi = bootstrap_diff_ci(a, b, resamples=500, seed=1)
    assert lo < 0.30 < hi


def test_cluster_bootstrap_is_wider_than_naive_when_items_cluster():
    from nyaya_verify.evaluation.stats import cluster_bootstrap_mean, cluster_wilson
    # 10 clusters of 50 items; two clusters fail completely: naive n=500 would give a tight CI
    vals, cl = [], []
    for c in range(10):
        vals += [0 if c < 2 else 1] * 50
        cl += [f"c{c}"] * 50
    lo, hi = cluster_bootstrap_mean(vals, cl, resamples=500, seed=2)
    assert hi - lo > 0.2
    w = cluster_wilson(vals, cl)
    assert w["clusters"] == 10 and w["clusters_all_hit"] == 8


def test_cluster_wilson_few_templates_cannot_certify_98():
    from nyaya_verify.evaluation.stats import cluster_wilson
    w = cluster_wilson([1] * 1200, [f"t{i % 14}" for i in range(1200)])
    assert w["lo"] < 0.98
