"""Download helpers: selection, path safety, checksum handling (no network)."""
import hashlib
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import fetch_era5 as E  # noqa: E402
import fetch_raw as F  # noqa: E402


def test_default_selection_matches_what_the_pipeline_reads():
    rows = F.select(F.read_manifest(), F.DEFAULT_SOURCES)
    srcs = {F.source_of(r["file"]) for r in rows}
    assert srcs == set(F.DEFAULT_SOURCES)
    assert not any(r["file"].endswith(".md5") for r in rows)
    assert len(rows) >= 30 and all(r["url"].startswith("https://") for r in rows)


def test_big_unneeded_sources_are_not_in_the_default_set():
    for s in ("global_fire_atlas_zenodo_v20250411", "sentinel2_l2a", "imd_gridded", "era5_land"):
        assert s not in F.DEFAULT_SOURCES


def test_target_path_blocks_escapes(tmp_path):
    assert F.target_path(str(tmp_path), "data/raw/x/a.tif") == str(tmp_path / "x" / "a.tif")
    for bad in ("data/raw/../../etc/passwd", "/etc/passwd", "data/other/a", "data/raw/x/../../../y"):
        with pytest.raises(ValueError):
            F.target_path(str(tmp_path), bad)


def _write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "wb").write(data)


def row(tmp_path, name, content, src="copernicus_dem_glo30", sha=None):
    return {"file": f"data/raw/{src}/{name}", "url": "https://example.org/x", "sha256": sha or hashlib.sha256(content).hexdigest()}


def test_existing_valid_file_is_skipped_not_redownloaded(tmp_path, monkeypatch):
    r = row(tmp_path, "a.tif", b"hello")
    p = F.target_path(str(tmp_path), r["file"]); os.makedirs(os.path.dirname(p)); open(p, "wb").write(b"hello")
    monkeypatch.setattr(F, "download", lambda *a, **k: pytest.fail("should not download"))
    assert F.fetch([r], str(tmp_path), say=lambda m: None)["skipped"] == 1


def test_checksum_mismatch_deletes_file_and_raises(tmp_path, monkeypatch):
    r = row(tmp_path, "a.tif", b"hello", sha="0" * 64)
    monkeypatch.setattr(F, "download", lambda url, path, **k: _write(path, b"tampered"))
    with pytest.raises(RuntimeError, match="checksum"):
        F.fetch([r], str(tmp_path), say=lambda m: None)
    assert not os.path.exists(F.target_path(str(tmp_path), r["file"]))


def test_moving_osm_snapshot_only_warns(tmp_path, monkeypatch):
    r = row(tmp_path, "x.osm.pbf", b"new", src="osm_geofabrik", sha="0" * 64)
    monkeypatch.setattr(F, "download", lambda url, path, **k: _write(path, b"new"))
    res = F.fetch([r], str(tmp_path), say=lambda m: None)
    assert res["downloaded"] == 1 and "newer snapshot" in res["warnings"][0]


# ---- ERA5
import threading  # noqa: E402


def test_era5_months_cover_the_training_period_and_requests_are_yearly():
    months = E.months_from_manifest()
    assert months[0] == "2016-01" and "2018-04" in months and "2024-12" in months and len(months) >= 120
    groups = E.year_groups(months)
    assert len(groups) <= 12 and all(len({m[:4] for m in g}) == 1 for g in groups)
    req = E.request_for("2023", ["2023-02", "2023-03"])
    assert req["year"] == "2023" and req["month"] == ["02", "03"] and len(req["time"]) == 24 and len(req["day"]) == 31
    assert len(req["variable"]) == 6 and req["area"] == [31.6, 77.4, 28.5, 81.2]


def test_runs_never_bridge_a_gap():
    assert E.runs_of_consecutive(["2020-01", "2020-02", "2020-04"]) == [["2020-01", "2020-02"], ["2020-04"]]
    assert E.runs_of_consecutive(["2019-12", "2020-01"]) == [["2019-12", "2020-01"]]


def test_era5_file_validity_check(tmp_path):
    good, bad, tiny = tmp_path / "g.nc", tmp_path / "b.nc", tmp_path / "t.nc"
    good.write_bytes(b"CDF\x01" + b"0" * 200_000)
    bad.write_bytes(b"<html>" + b"0" * 200_000)
    tiny.write_bytes(b"CDF\x01")
    assert E.is_good(str(good)) and not E.is_good(str(bad)) and not E.is_good(str(tiny)) and not E.is_good(str(tmp_path / "none"))


def test_error_classification():
    assert E.classify(Exception("The job has been rejected. Maximum number queued requests for this user")) == "queue_full"
    assert E.classify(Exception("Request is too large: cost limits exceeded")) == "too_large"
    assert E.classify(Exception("licence not accepted")) == "other"


class FakeClient:
    """Pretends to be cdsapi: fails with the scripted errors first, then writes a valid file."""
    def __init__(self, errors=(), max_months=99):
        self.errors, self.calls, self.max_months = list(errors), [], max_months

    def retrieve(self, name, req, target):
        self.calls.append(list(req["month"]))
        if self.errors:
            raise Exception(self.errors.pop(0))
        if len(req["month"]) > self.max_months:
            raise Exception("Request is too large")
        with open(target, "wb") as f:
            f.write(b"CDF\x01" + b"0" * 200_000)


def run(tmp_path, client, months):
    lock, sleeps = threading.Lock(), []
    n = E.fetch_run(client, months, str(tmp_path), lock, say=lambda m: None, sleep=sleeps.append)
    return n, sleeps


def test_queue_full_waits_and_retries_instead_of_failing(tmp_path):
    c = FakeClient(errors=["Maximum number queued requests for this user"] * 2)
    n, sleeps = run(tmp_path, c, ["2016-01", "2016-02"])
    assert n == 2 and sleeps == [60, 120] and len(c.calls) == 3 and E.load_chunks(str(tmp_path)) == {"2016-01": 2}


def test_too_large_year_is_split_until_it_fits(tmp_path):
    months = [f"2017-{m:02d}" for m in range(1, 13)]
    c = FakeClient(max_months=3)
    n, _ = run(tmp_path, c, months)
    assert n == 12 and sorted(E.load_chunks(str(tmp_path)).items()) == [("2017-01", 3), ("2017-04", 3), ("2017-07", 3), ("2017-10", 3)]
    assert len(E.covered_months(E.load_chunks(str(tmp_path)))) == 12


def test_unknown_errors_are_not_retried_forever(tmp_path):
    c = FakeClient(errors=["required licences not accepted"])
    with pytest.raises(Exception, match="licences"):
        run(tmp_path, c, ["2016-01"])
    assert len(c.calls) == 1


def test_plan_skips_finished_chunks_and_resumes_the_rest(tmp_path):
    months = [f"2018-{m:02d}" for m in range(1, 13)]
    run(tmp_path, FakeClient(max_months=6), months)
    assert E.plan(months, str(tmp_path)) == []
    (tmp_path / "era5land_uttarakhand_2018-07.nc").unlink()                 # a damaged or missing file is fetched again
    assert E.plan(months, str(tmp_path)) == [[f"2018-{m:02d}" for m in range(7, 13)]]


def test_files_sort_in_time_order(tmp_path):
    names = [os.path.basename(E.file_for(str(tmp_path), m)) for m in ("2019-01", "2016-01", "2026-01", "2018-07")]
    assert sorted(names) == [os.path.basename(E.file_for(str(tmp_path), m)) for m in ("2016-01", "2018-07", "2019-01", "2026-01")]


def test_era5_requires_a_key(monkeypatch, tmp_path):
    pytest.importorskip("cdsapi")
    monkeypatch.delenv("CDSAPI_KEY", raising=False)
    with pytest.raises(SystemExit, match="CDSAPI_KEY"):
        E.main(["--dest", str(tmp_path)])
