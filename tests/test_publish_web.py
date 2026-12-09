"""Tests for the website publish step. Skipped without the ML/geo libraries."""
import os
import sys

import pytest

np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")
pytest.importorskip("geopandas")
pytest.importorskip("pyproj")
pytest.importorskip("rasterio")

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from integration.publish_web import cell_squares, fire_days, history, write_json  # noqa: E402


def _fires():
    d = pd.to_datetime(["2018-03-30", "2018-04-02", "2018-12-01", "2019-04-01", "2019-04-01", "2026-06-29", "2020-04-05"])
    return pd.DataFrame({"cell_id": [1, 1, 1, 2, 3, 2, 1], "date": d,
                         "fire": [True, True, True, True, True, True, True],
                         "is_forest": [True, True, True, True, False, True, True]})


def test_only_forest_fires_inside_the_label_dates_are_counted():
    f = fire_days(_fires(), pd.Timestamp("2018-04-01"), pd.Timestamp("2026-06-28"), end_month=6)
    assert len(f) == 4                                       # drops before start, after end, and non-forest
    assert sorted(f["season"].tolist()) == [2018, 2019, 2019, 2020]


def test_history_totals_add_up():
    f = fire_days(_fires(), pd.Timestamp("2018-04-01"), pd.Timestamp("2026-06-28"), end_month=6)
    h = history(f, pd.Series({1: "A", 2: "B"}), [2018, 2019, 2020], [2018], repeat_min=3)
    assert h["total"] == 4 == sum(h["by_season"].values())
    assert sum(sum(v.values()) for v in h["by_district_season"].values()) == 4
    assert sum(h["by_season_month"].values()) == 4
    assert h["repeat_cells"] == 1                            # cell 1 burned in 2018, 2019 and 2020 seasons


def test_history_refuses_cells_without_a_district():
    f = fire_days(_fires(), pd.Timestamp("2018-04-01"), pd.Timestamp("2026-06-28"), end_month=6)
    with pytest.raises(ValueError):
        history(f, pd.Series({1: "A"}), [2018, 2019, 2020], [], repeat_min=3)


def test_cell_squares_are_1_km():
    sq = cell_squares(np.array([400500.0]), np.array([3300500.0]), 1000, "EPSG:32644")[0]
    lon, lat = sq[:, 0], sq[:, 1]
    assert lon[1] > lon[0] and lat[2] > lat[1]                # SW, SE, NE, NW order
    km_per_deg_lat = 111.0
    assert abs((lat[3] - lat[0]) * km_per_deg_lat - 1.0) < 0.02


def test_only_known_files_can_be_written(tmp_path):
    write_json(str(tmp_path), "meta.json", {"a": 1})
    with pytest.raises(ValueError):
        write_json(str(tmp_path), "../escape.json", {})
