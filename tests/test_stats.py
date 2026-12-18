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
