"""Which district and division (Garhwal or Kumaon) each 1 km grid cell belongs to.

District boundaries (geoBoundaries, 2021) and the state outline (2011) do not line up exactly, so
a few cells near the state border fall just outside every district of the state. Each cell is
therefore given the NEAREST district of the region (distance 0 when it lies inside one), and the
distance is kept so those border cells can be checked.

Used for the regional holdout test (docs/MODEL.md, M5) and the patrol lists per district.

Output: districts.parquet (cell_id, district, division, dist_to_district_m) in the region's
output folder.

Usage:  python -m imagery.districts config/uttarakhand.yaml
"""
from __future__ import annotations

import os
import sys

import geopandas as gpd
import pandas as pd

from imagery.grid import load_config


def division_of(districts: pd.Series, divisions: dict[str, list[str]]) -> pd.Series:
    """Map district names to their division. Every district must belong to exactly one."""
    lookup = {}
    for div, names in divisions.items():
        for n in names:
            if n in lookup:
                raise ValueError(f"district {n} is listed in two divisions")
            lookup[n] = div
    out = districts.map(lookup)
    if out.isna().any():
        raise ValueError(f"districts without a division: {sorted(districts[out.isna()].unique())}")
    return out


def assign_nearest(cells: gpd.GeoDataFrame, districts: gpd.GeoDataFrame, crs: str) -> pd.DataFrame:
    """Nearest district for each cell centre, measured in metres in `crs`."""
    c = cells.to_crs(crs)
    d = districts[["shapeName", "geometry"]].to_crs(crs)
    j = gpd.sjoin_nearest(c, d, how="left", distance_col="dist_to_district_m")
    j = j[~j.index.duplicated(keep="first")]          # a point on a shared border can match twice
    return pd.DataFrame({"cell_id": j["cell_id"].to_numpy(), "district": j["shapeName"].to_numpy(),
                         "dist_to_district_m": j["dist_to_district_m"].to_numpy()})


def build(cfg: dict, out_dir: str | None = None) -> pd.DataFrame:
    out_dir = out_dir or cfg["output_dir"]
    dc = cfg["districts"]
    names = [n for v in dc["divisions"].values() for n in v]
    allx = gpd.read_file(dc["source_file"])
    region = allx[allx["shapeName"].isin(names)]
    missing = sorted(set(names) - set(region["shapeName"]))
    if missing:
        raise ValueError(f"districts not found in {dc['source_file']}: {missing}")
    if region["shapeName"].duplicated().any():
        raise ValueError("a district name appears more than once in the boundary file")
    grid = pd.read_parquet(os.path.join(cfg["output_dir"], "grid.parquet"), columns=["cell_id", "lon", "lat"])
    pts = gpd.GeoDataFrame(grid[["cell_id"]], geometry=gpd.points_from_xy(grid["lon"], grid["lat"]), crs="EPSG:4326")
    out = assign_nearest(pts, region, cfg["grid"]["crs"])
    if len(out) != len(grid):
        raise ValueError("some cells got no district")
    out["division"] = division_of(out["district"], dc["divisions"])
    out.to_parquet(os.path.join(out_dir, "districts.parquet"), index=False)
    return out


if __name__ == "__main__":
    cfg = load_config(sys.argv[1])
    out = build(cfg, sys.argv[2] if len(sys.argv) > 2 else None)
    print(out.groupby(["division", "district"]).size().to_string())
    outside = out["dist_to_district_m"] > 0
    print(f"cells outside every district, given the nearest: {int(outside.sum())}; "
          f"largest distance {out['dist_to_district_m'].max():.0f} m")
