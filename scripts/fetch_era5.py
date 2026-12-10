"""Download ERA5-Land hourly weather (t2m, d2m, u10, v10, tp, swvl1 over Uttarakhand) from the Copernicus Climate Data Store.

Needs a FREE Copernicus account (you create it; I cannot): https://cds.climate.copernicus.eu , accept the ERA5-Land licence on the dataset page,
then copy your personal access token. It is read from the CDSAPI_KEY environment variable (never write it into code or git).

    python scripts/fetch_era5.py --dest /content/drive/MyDrive/agnimarg/era5_land_v2

Why whole years: Copernicus allows only a few queued requests per user and rejects the rest. One request per calendar year (about 11 in
total) fits; if a year is "too large" it is split in halves automatically, down to single months. If the queue is full the request waits
and tries again instead of failing. A file is named after its first month (era5land_uttarakhand_2016-01.nc), so names still sort in time
order, which ml/features_weather.py needs. `chunks.json` in the destination records which months each finished file covers; re-running
continues where it stopped."""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.path.insert(0, os.path.dirname(__file__))
import fetch_raw  # noqa: E402

AREA = [31.6, 77.4, 28.5, 81.2]        # N, W, S, E: the same box the teammate used (manifest notes)
VARIABLES = ["2m_temperature", "2m_dewpoint_temperature", "10m_u_component_of_wind", "10m_v_component_of_wind",
             "total_precipitation", "volumetric_soil_water_layer_1"]
URL = "https://cds.climate.copernicus.eu/api"
QUEUE_WORDS = ("maximum number", "queued", "too many", "429", "rate limit", "temporarily")
TOO_LARGE_WORDS = ("too large", "cost limit", "exceeds the limit", "request is too big", "limits for this dataset")
WAIT_SECONDS = (60, 120, 300, 600)      # growing pauses when the queue is full
MAX_WAITS = 60


def months_from_manifest() -> list[str]:
    out = []
    for r in fetch_raw.read_manifest():
        m = re.search(r"era5land_uttarakhand_(\d{4}-\d{2})\.nc$", r["file"])
        if m:
            out.append(m.group(1))
    return sorted(out)


def year_groups(months: list[str]) -> list[list[str]]:
    groups: dict[str, list[str]] = {}
    for m in sorted(months):
        groups.setdefault(m[:4], []).append(m)
    return list(groups.values())


def runs_of_consecutive(months: list[str]) -> list[list[str]]:
    """Split a sorted list of 'YYYY-MM' into runs with no gap (a gap would break the hourly record)."""
    def idx(m):
        return int(m[:4]) * 12 + int(m[5:]) - 1
    out: list[list[str]] = []
    for m in sorted(months):
        if out and idx(m) == idx(out[-1][-1]) + 1:
            out[-1].append(m)
        else:
            out.append([m])
    return out


def request_for(year: str, months: list[str]) -> dict:
    return {"variable": VARIABLES, "year": year, "month": [m[5:] for m in months], "day": [f"{d:02d}" for d in range(1, 32)],
            "time": [f"{h:02d}:00" for h in range(24)], "area": AREA, "data_format": "netcdf", "download_format": "unarchived"}


def is_good(path: str) -> bool:
    """A finished file is either a netCDF (CDF/HDF magic) or a zip of netCDFs (features_weather.py reads both)."""
    try:
        with open(path, "rb") as f:
            head = f.read(4)
        return os.path.getsize(path) > 100_000 and (head[:3] == b"CDF" or head == b"\x89HDF" or head[:2] == b"PK")
    except OSError:
        return False


def classify(error: Exception) -> str:
    msg = str(error).lower()
    if any(w in msg for w in TOO_LARGE_WORDS):
        return "too_large"
    if any(w in msg for w in QUEUE_WORDS):
        return "queue_full"
    return "other"


def file_for(dest: str, start_month: str) -> str:
    return os.path.join(dest, f"era5land_uttarakhand_{start_month}.nc")


def load_chunks(dest: str) -> dict[str, int]:
    """{start month: number of months} for files that are finished and valid."""
    path = os.path.join(dest, "chunks.json")
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        raw = json.load(f)
    return {s: n for s, n in raw.items() if is_good(file_for(dest, s))}


def save_chunk(dest: str, start: str, n: int, lock) -> None:
    with lock:
        chunks = {}
        path = os.path.join(dest, "chunks.json")
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                chunks = json.load(f)
        chunks[start] = n
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(chunks, f, indent=1, sort_keys=True)
        os.replace(path + ".tmp", path)


def covered_months(chunks: dict[str, int]) -> set[str]:
    out = set()
    for start, n in chunks.items():
        y, m = int(start[:4]), int(start[5:])
        for k in range(n):
            out.add(f"{y + (m - 1 + k) // 12:04d}-{(m - 1 + k) % 12 + 1:02d}")
    return out


def fetch_run(client, run: list[str], dest: str, lock, say=print, sleep=time.sleep) -> int:
    """Download one run of consecutive months within a year; split it if the server says it is too large. Returns months fetched."""
    waits = 0
    while True:
        try:
            target = file_for(dest, run[0])
            client.retrieve("reanalysis-era5-land", request_for(run[0][:4], run), target + ".part")
            os.replace(target + ".part", target)
            if not is_good(target):
                os.remove(target)
                raise RuntimeError(f"{run[0]}: downloaded file is not a valid netCDF")
            save_chunk(dest, run[0], len(run), lock)
            return len(run)
        except RuntimeError:
            raise
        except Exception as e:
            kind = classify(e)
            if kind == "too_large" and len(run) > 1:
                half = len(run) // 2
                say(f"{run[0]}..{run[-1]} too large for one request; splitting")
                return fetch_run(client, run[:half], dest, lock, say, sleep) + fetch_run(client, run[half:], dest, lock, say, sleep)
            if kind == "queue_full" and waits < MAX_WAITS:
                pause = WAIT_SECONDS[min(waits, len(WAIT_SECONDS) - 1)]
                waits += 1
                say(f"{run[0]}: queue is full, waiting {pause}s (attempt {waits})")
                sleep(pause)
                continue
            raise


def plan(months: list[str], dest: str) -> list[list[str]]:
    done = covered_months(load_chunks(dest))
    todo: list[list[str]] = []
    for group in year_groups(months):
        todo += runs_of_consecutive([m for m in group if m not in done])
    return todo


def main(argv=None) -> None:
    import threading

    import cdsapi
    p = argparse.ArgumentParser()
    p.add_argument("--dest", required=True)
    p.add_argument("--workers", type=int, default=2)
    p.add_argument("--months", nargs="*", default=None)
    a = p.parse_args(argv)
    key = os.environ.get("CDSAPI_KEY")
    if not key:
        raise SystemExit("Set CDSAPI_KEY first (your Copernicus CDS personal access token).")
    os.makedirs(a.dest, exist_ok=True)
    months = sorted(a.months or months_from_manifest())
    todo = plan(months, a.dest)
    print(f"{len(months)} months wanted; {len(todo)} request(s) to make", flush=True)
    client = cdsapi.Client(url=URL, key=key, quiet=True, retry_max=5, sleep_max=60)
    lock = threading.Lock()
    done = failed = 0
    with ThreadPoolExecutor(a.workers) as ex:
        futs = {ex.submit(fetch_run, client, run, a.dest, lock): run for run in todo}
        for f in as_completed(futs):
            try:
                done += f.result()
            except Exception as e:                      # keep going; a re-run picks up the failures
                failed += 1
                print("FAILED", futs[f][0], str(e)[:300])
            print(f"months fetched: {done}; failed requests: {failed}", flush=True)
    if failed:
        raise SystemExit(f"{failed} request(s) failed. Run the same command again to retry them.")


if __name__ == "__main__":
    main(sys.argv[1:])
