"""Tests for the model metrics, baselines, district mapping and training rules.
Skipped where the ML libraries are missing (the team's CI installs requirements.txt only)."""
import os
import sys

import pytest

np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")
pytest.importorskip("sklearn")
pytest.importorskip("lightgbm")
pytest.importorskip("xgboost")
pytest.importorskip("geopandas")
pytest.importorskip("rasterio")

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
import yaml  # noqa: E402

import sentinel  # noqa: E402  (backend/, put on the path by conftest.py)
from imagery.districts import division_of  # noqa: E402
from ml import metrics as M  # noqa: E402
from ml.baselines import Climatology, heuristic_score  # noqa: E402
from ml.train import calibrate, feature_list, fit_lightgbm, guard, roles  # noqa: E402

CFG = yaml.safe_load(open(os.path.join(os.path.dirname(__file__), "..", "config", "uttarakhand.yaml"), encoding="utf-8"))


# ---- metrics against hand-worked answers ----

def test_weights_count_like_repeated_rows():
    rng = np.random.default_rng(0)
    y = rng.random(400) < 0.1
    p = rng.random(400)
    w = rng.integers(1, 4, 400)
    rep = np.repeat(np.arange(400), w)
    assert M.average_precision(y, p, w) == pytest.approx(M.average_precision(y[rep], p[rep]))
    assert M.brier(y, p, w) == pytest.approx(M.brier(y[rep], p[rep]))


def test_brier_by_hand():
    assert M.brier([1, 0], [0.8, 0.4]) == pytest.approx((0.04 + 0.16) / 2)


def test_ece_is_zero_when_bins_match_and_known_otherwise():
    y = np.array([0, 0, 0, 1] * 2)                 # each bin: 4 rows, one fire -> rate 0.25
    assert M.ece(y, np.full(8, 0.25), bins=2) == pytest.approx(0.0)
    assert M.ece(y, np.full(8, 0.5), bins=2) == pytest.approx(0.25)


def test_relative_value_perfect_and_useless():
    y = np.array([1, 0, 0, 0, 0, 0, 0, 0, 0, 0])
    assert M.relative_value(y, y.astype(float), alpha=0.05) == pytest.approx(1.0)
    assert M.relative_value(y, np.zeros(10), alpha=0.2) == pytest.approx(0.0)    # never acting is the climate choice here


def test_patrol_capture_by_hand():
    day = np.array([1, 1, 1, 1, 2, 2, 2, 2])
    y = np.array([1, 0, 0, 0, 0, 0, 1, 0])
    p = np.array([0.9, 0.1, 0.2, 0.3, 0.9, 0.8, 0.7, 0.1])
    assert M.patrol_capture(y, p, day, share=0.25) == pytest.approx(0.5)   # top 1 of 4 each day
    assert M.patrol_capture(y, p, day, share=0.75) == pytest.approx(1.0)


def test_patrol_capture_counts_sampled_rows_by_weight():
    # one no-fire row standing for 9 cells ranks first: the top 10% (1 cell) is taken by it
    y, p, day, w = np.array([0, 1]), np.array([0.9, 0.5]), np.array([1, 1]), np.array([9.0, 1.0])
    assert M.patrol_capture(y, p, day, w, share=0.1) == pytest.approx(0.0)
    assert M.patrol_capture(y, p, day, w, share=0.95) == pytest.approx(1.0)


def test_bootstrap_draws_whole_days_and_repeats():
    day = np.array([1, 1, 2, 2, 3])
    seen = M.bootstrap_days(day, lambda m: m.copy(), reps=20, seed=1)
    assert all(r[0] == r[1] and r[2] == r[3] for r in seen)          # rows of one day move together
    again = M.bootstrap_days(day, lambda m: m.copy(), reps=20, seed=1)
    assert np.array_equal(seen, again)


# ---- baselines ----

def test_heuristic_matches_the_prototype_formula():
    rng = np.random.default_rng(2)
    t, h, wind = rng.uniform(-5, 45, 300), rng.uniform(0, 100, 300), rng.uniform(0, 15, 300)
    ours = heuristic_score(t, h, wind)
    proto = [sentinel.compute_risk_score(a, b, c * 3.6) for a, b, c in zip(t, h, wind)]
    assert np.allclose(ours, proto)


def test_climatology_shrinks_toward_the_month_rate():
    cell = np.array([1] * 10 + [2] * 10)
    month = np.full(20, 4)
    fire = np.array([1] * 5 + [0] * 5 + [0] * 10)
    c = Climatology(pseudo_days=10).fit(cell, month, fire, np.ones(20))
    # month rate 5/20 = 0.25; cell 1: (5 + 10*0.25) / (10 + 10) = 0.375; cell 2: 2.5/20 = 0.125
    assert c.predict([1, 2, 3], [4, 4, 4]) == pytest.approx([0.375, 0.125, 0.25])


# ---- training rules ----

def test_features_never_include_identifiers_or_the_label():
    m = CFG["model"]
    for with_loc in (False, True):
        assert not set(feature_list(m, with_loc)) & set(m["never_features"])
    bad = {**m, "features": m["features"] + ["fire"]}
    with pytest.raises(ValueError):
        feature_list(bad)


def test_test_seasons_are_used_only_for_testing():
    r = roles(list(range(2018, 2027)), CFG["table"]["splits"], CFG["model"])
    assert r["test"] == [2024, 2025, 2026] and r["calibrate"] == [2023]
    used_before = set(r["tune_train"]) | set(r["tune_check"]) | set(r["fit"]) | set(r["calibrate"])
    assert not used_before & set(r["test"])
    assert max(r["fit"]) < min(r["calibrate"]) < min(r["test"])


def test_guard_stops_rows_from_a_forbidden_season():
    df = pd.DataFrame({"season": [2022, 2024]})
    with pytest.raises(ValueError):
        guard(df, [2018, 2019, 2020, 2021, 2022], "fit")


def _toy(n=3000, seed=0):
    rng = np.random.default_rng(seed)
    X = pd.DataFrame({"a": rng.normal(size=n), "b": rng.normal(size=n)})
    y = (rng.random(n) < 1 / (1 + np.exp(-(2 * X["a"] - 3)))).astype(int)
    return X, y, np.ones(n)


def test_same_seed_gives_the_same_predictions():
    X, y, w = _toy()
    fixed = CFG["model"]["lightgbm"]["fixed"]
    p1 = fit_lightgbm(X, y, w, {"num_leaves": 7}, fixed, seed=5, n_trees=50).predict_proba(X)[:, 1]
    p2 = fit_lightgbm(X, y, w, {"num_leaves": 7}, fixed, seed=5, n_trees=50).predict_proba(X)[:, 1]
    assert np.array_equal(p1, p2)


def test_calibration_never_reverses_the_order():
    X, y, w = _toy(seed=1)
    raw = np.random.default_rng(3).random(len(y))
    cal = calibrate(raw, y, w).predict(raw)
    order = np.argsort(raw)
    assert np.all(np.diff(cal[order]) >= -1e-12)
    assert cal.min() >= 0 and cal.max() <= 1


# ---- districts ----

def test_every_district_has_exactly_one_division():
    div = CFG["districts"]["divisions"]
    names = [n for v in div.values() for n in v]
    assert len(names) == len(set(names)) == 13
    assert set(division_of(pd.Series(names), div)) == {"garhwal", "kumaon"}
    with pytest.raises(ValueError):
        division_of(pd.Series(["Shimla"]), div)
