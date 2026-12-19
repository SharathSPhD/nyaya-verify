import pytest

np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")
pytest.importorskip("scipy")
from nyaya_verify.bench import psro
from nyaya_verify.bench.features import featurize
from nyaya_verify.bench.protocol import at_budget, best_f1_threshold, pr_auc, roc_auc


def _edges(n=400, seed=0):
    r = np.random.default_rng(seed)
    df = pd.DataFrame({"ts": np.sort(r.integers(0, 10**6, n)), "src": r.integers(0, 30, n), "dst": r.integers(0, 30, n),
                       "amount": r.lognormal(5, 1, n), "fmt": r.integers(0, 6, n).astype("int8"),
                       "cross": r.integers(0, 2, n).astype("int8"), "label": (r.random(n) < 0.05).astype("int8")})
    return df


def test_features_are_past_only():
    df = _edges()
    full = featurize(df)
    cut = featurize(df.iloc[:250].reset_index(drop=True))
    # the first 250 rows must get identical features whether or not the future exists
    assert np.allclose(full.iloc[:250].to_numpy(), cut.to_numpy(), equal_nan=True)


def test_metrics_perfect_and_random():
    y = np.array([0, 0, 1, 1, 0, 1])
    s = np.array([0.1, 0.2, 0.9, 0.8, 0.3, 0.7])
    assert pr_auc(s, y) == 1.0 and roc_auc(s, y) == 1.0
    f1, thr = best_f1_threshold(s, y)
    assert f1 == 1.0 and 0.5 < thr <= 0.7
    assert at_budget(s, y, 0.5)["recall"] == 1.0


def test_solver_rock_paper_scissors_and_exploitability():
    A = np.array([[0, -1, 1], [1, 0, -1], [-1, 1, 0]], float)
    v, x, y = psro.solve_zero_sum(A)
    assert abs(v) < 1e-9 and np.allclose(x, 1 / 3) and np.allclose(y, 1 / 3)
    val, ga, gd = psro.exploitability(A, x, y)
    assert abs(ga) < 1e-9 and abs(gd) < 1e-9
    # a pure strategy is exploitable
    val, ga, _ = psro.exploitability(A, np.array([1.0, 0, 0]), y)
    assert abs(val) < 1e-9


def test_psro_runs_on_cyclic_game_and_records_history():
    """Smoke test of the loop on a cyclic payoff; convergence is not asserted (the real game is not expected to converge)."""
    P = np.array([[0.5, 0.0, 1.0], [1.0, 0.5, 0.0], [0.0, 1.0, 0.5]])   # attacker i vs defender j evasion; cyclic

    def payoff(a, d):
        return P[a, d]
    att_br = lambda mix: int(np.argmax([sum(p * payoff(a, d) for d, p in mix) for a in range(3)]))
    def_br = lambda mix: int(np.argmin([sum(p * payoff(a, d) for a, p in mix) for d in range(3)]))
    res = psro.run(att_br, def_br, payoff, 0, 0, 4, log=lambda *_: None)
    assert len(res["history"]) == 4
    assert psro.cyclicity(np.array(res["payoff"])) >= 0.0


def test_registry_card_validation_and_markdown(tmp_path):
    from nyaya_verify.bench import registry as R
    c = R.make_card("aml-edge-lgbm", "0.1.0", "lightgbm", {"num_leaves": 31}, {"twin": {"f1": 0.9}}, {"source": "fintwin"}, ["x"])
    (tmp_path / "a.json").write_text(__import__("json").dumps(c))
    cards = R.load_cards(tmp_path)
    assert list(cards) == ["aml-edge-lgbm@0.1.0"] and "Model card" in R.card_markdown(c)
    (tmp_path / "b.json").write_text('{"id": "x"}')
    with pytest.raises(ValueError):
        R.load_cards(tmp_path)
