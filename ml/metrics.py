"""Scores for the fire-risk forecast (docs/MODEL.md, M8). Every function takes sampling weights,
because the table keeps only a sample of no-fire rows and each kept row stands for 1 / rate rows.

  average_precision   PR-AUC: how well real fires are ranked above non-fires (good for rare events)
  brier               mean squared gap between probability and outcome (lower is better)
  reliability_table   predicted vs observed fire rate in bins holding equal weight
  ece                 expected calibration error: weighted mean gap in that table
  relative_value      cost-loss value: share of the benefit of a perfect forecast that acting on
                      this forecast gives, for one cost/loss ratio (1 = perfect, 0 = no better
                      than always or never acting, negative = worse)
  patrol_capture      share of fire cell-days that fall in each day's top-ranked share of cells
  bootstrap_days      confidence ranges by resampling whole days (fires on one day are linked)
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score


def _w(y, w):
    return np.ones(len(y), dtype=np.float64) if w is None else np.asarray(w, dtype=np.float64)


def average_precision(y, p, w=None) -> float:
    y, w = np.asarray(y), _w(y, w)
    keep = w > 0
    return float(average_precision_score(y[keep], np.asarray(p)[keep], sample_weight=w[keep]))


def brier(y, p, w=None) -> float:
    y, p = np.asarray(y, dtype=np.float64), np.asarray(p, dtype=np.float64)
    return float(np.average((p - y) ** 2, weights=_w(y, w)))


def reliability_table(y, p, w=None, bins: int = 10) -> pd.DataFrame:
    """Sort rows by probability and cut them into `bins` groups of equal total weight."""
    y, p, w = np.asarray(y, dtype=np.float64), np.asarray(p, dtype=np.float64), _w(y, w)
    order = np.argsort(p, kind="stable")
    y, p, w = y[order], p[order], w[order]
    cw = np.cumsum(w)
    b = np.minimum((cw - w / 2) / cw[-1] * bins, bins - 1).astype(int)   # bin of each row's weight midpoint
    rows = []
    for k in range(bins):
        m = b == k
        if not m.any():
            continue
        wk = w[m].sum()
        rows.append({"bin": k, "weight": wk, "mean_predicted": np.average(p[m], weights=w[m]),
                     "observed_rate": np.average(y[m], weights=w[m]), "p_min": p[m].min(), "p_max": p[m].max()})
    return pd.DataFrame(rows)


def ece(y, p, w=None, bins: int = 10) -> float:
    t = reliability_table(y, p, w, bins)
    return float(np.average(np.abs(t["mean_predicted"] - t["observed_rate"]), weights=t["weight"]))


def relative_value(y, p, alpha: float, w=None) -> float:
    """Act (patrol) when p >= alpha, where alpha = cost of acting / loss avoided by acting.
    Mean expense per cell-day, in units of that loss, with base rate s, hit rate H and false-alarm
    rate F: acting costs alpha each time, and every fire not acted on costs 1:
        forecast = alpha * (H*s + F*(1-s)) + (1-H)*s
        climate  = min(alpha, s)     (the better of always acting and never acting)
        perfect  = alpha * s         (act exactly on the fire cell-days)
    value = (climate - forecast) / (climate - perfect)."""
    y, p, w = np.asarray(y, dtype=bool), np.asarray(p), _w(y, w)
    s = np.average(y, weights=w)
    act = p >= alpha
    hits = w[y & act].sum() / w[y].sum()                   # hit rate H
    false_alarms = w[~y & act].sum() / w[~y].sum()         # false alarm rate F
    e_forecast = alpha * (hits * s + false_alarms * (1 - s)) + (1 - hits) * s
    e_climate = min(alpha, s)
    e_perfect = alpha * s
    return float((e_climate - e_forecast) / (e_climate - e_perfect))


def patrol_capture(y, p, day, w=None, share: float = 0.01) -> float:
    """For each day, rank that day's cells by p and take the top `share` of them (by weight, so a
    sampled no-fire row counts for the cells it stands for). Returns fire cell-days captured /
    all fire cell-days."""
    df = pd.DataFrame({"y": np.asarray(y, dtype=np.float64), "p": np.asarray(p), "d": np.asarray(day), "w": _w(y, w)})
    df = df.sort_values(["d", "p"], ascending=[True, False], kind="stable")
    cw = df.groupby("d")["w"].cumsum()
    tot = df.groupby("d")["w"].transform("sum")
    inside = (cw - df["w"]) < share * tot                  # the row starts inside the top share
    fires = (df["y"] * df["w"]).sum()
    return float((df["y"] * df["w"])[inside].sum() / fires) if fires > 0 else float("nan")


def bootstrap_days(day, fn, reps: int, seed: int) -> np.ndarray:
    """Call fn(multiplier) `reps` times. multiplier[i] = how many times row i's day was drawn when
    whole days are drawn with replacement; fn multiplies its weights by it."""
    day = np.asarray(day)
    uniq, inv = np.unique(day, return_inverse=True)
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(reps):
        counts = np.bincount(rng.integers(0, len(uniq), len(uniq)), minlength=len(uniq))
        out.append(fn(counts[inv].astype(np.float64)))
    return np.asarray(out)
