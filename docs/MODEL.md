# MODEL.md: Agnimarg model decisions

Approved by Ayush on 2026-11-16.
Section 8 (results) added on 2026-12-09.
[mine] = Claude's inference or estimate, not a measured or sourced fact.

---

## 1. What the software delivers

One website for forest department staff and district administration, run on localhost first and
hosted later, covering one region at a time.

| Part | In the software? | Method |
|------|------------------|--------|
| Fire history (past detections, burned areas, repeat-fire zones) | Yes | Maps from FIRMS and the Global Fire Atlas; no ML |
| Current detections | Yes | Live FIRMS feed, clustered with DBSCAN; no ML |
| Risk forecast with calibrated probabilities | Yes | LightGBM (section 3) |
| Ranked patrol list | Yes | Ranking of risk-forecast cells per district |
| Exposure | Yes | Villages and roads inside precautionary threat zones or high-risk cells |
| Evacuation routing | Yes | Shortest path avoiding threat zones (Dijkstra, as in the prototype) |
| Spread, as needed for evacuation | Yes, precautionary only | Worst-case threat zones (section 4) |
| Validated spread forecasting | Research only | Physics-based cellular automaton, later ML correction |

## 2. Regions

- Region 1: Uttarakhand. Decided 2026-11-16.
- Region 2: not chosen. To be added only after Uttarakhand works end to end, as a test of whether
  the method transfers. Candidate evidence (VIIRS S-NPP, Feb-Jun 2017-2026, type 0, nominal/high
  confidence, NOT forest-masked so crop burning is included): Madhya Pradesh 481,149 detections;
  Odisha 288,577; Maharashtra 269,065; Chhattisgarh 265,272; Uttarakhand 89,819.
- Each region is one configuration file, so adding a region does not change the code.

Reason for the narrow coverage: the development PC has 7.7 GB RAM, 2 processor cores, no dedicated
graphics card and about 15 GB free disk (measured 2026-11-16).

## 3. Risk model (proposed decisions)

| # | Decision | Choice |
|---|----------|--------|
| M1 | Prediction unit | 1 km cell x 1 day, forest and scrub cells only |
| M2 | Label | At least one kept detection from VIIRS on S-NPP or NOAA-20 on that local (IST) date, from 2018-04-01 (when both satellites operate). Kept = FIRMS type 0, nominal/high confidence, centre not on a WorldCover cropland or built-up pixel. Revised 2026-11-17: each satellite alone misses about 60% of the cell-days the other detects |
| M3 | Model | LightGBM; XGBoost run once as a cross-check |
| M4 | Baselines to beat | Climatology (cell's historical fire rate for that month); the prototype's FWI-style heuristic; logistic regression |
| M5 | Split | Train on seasons to 2022, validate on 2023, test on 2024 onward. Also hold out a region: train Garhwal, test Kumaon, and the reverse |
| M6 | Imbalance | Keep all fire rows, sample no-fire rows, correct probabilities afterwards |
| M7 | Features | Weather (ERA5-Land daily values and rolling sums), terrain (elevation, slope, aspect), land cover, distance to roads and settlements, population, past fires (earlier dates only), day of year |
| M8 | Metrics | PR-AUC, Brier score, expected calibration error, reliability curve, cost-loss value |
| M9 | Reproducibility | Fixed seed, pinned library versions, each run records the manifest SHA-256 of its inputs |

Calibration: isotonic regression fitted on the validation season.

Leakage rule: no feature uses fire observations from the prediction date or later. Weather
history features use only days before the prediction date. Weather for the prediction date itself
is allowed, because in live use it comes from a forecast; in training it comes from ERA5-Land,
which is more accurate than any forecast, so live skill will be somewhat lower than test scores
until the model is tested on forecast weather. Automated tests check the history features on
every run. (Revised 2026-11-17.)

### Quality bars before the forecast is shown as a product
1. Beats all three baselines on the held-out seasons and on the held-out region.
2. Probabilities are calibrated: cells given 10% see fire on about 10% of such days.
3. Same inputs always give the same map.
4. A late or broken data feed is reported on the map, never hidden.
5. Known limits are printed on the product.

### Known limits
- Labels are satellite detections, so the model predicts satellite-visible fires. Small fires and
  fires under cloud or canopy are under-represented. Sentinel-2 burn scars (6 events so far) are an
  independent check, not a fix.
- ERA5-Land weather is about 9 km; one weather cell can span a valley and a ridge.
- ERA5-Land is published about 5 days late. The live forecast needs a forecast weather source,
  not yet chosen; the model must be tested on that source before release.
- 2024 was a severe season in Uttarakhand, so test scores may not reflect a typical year. [mine]
- A deep-learning model on space-time grids may do better. It will be compared on the same split
  once the tree model works; this needs a graphics card (Google Colab).
- Probabilities are calibrated on one season (2023, a quiet year), so they run low in busy
  years; the highest probability the current model gives is 10.7% (section 8).

## 4. Threat zones for exposure and evacuation

- From each active fire cluster, draw the area fire could plausibly reach in 1, 3 and 6 hours,
  stretched downwind and uphill.
- Spread rates are set deliberately high, from Global Fire Atlas speeds for Indian fires, checked
  against our Sentinel-2 burn scars. Values not yet derived.
- These are worst-case zones, not forecasts. They will often include villages the fire never
  reaches. The website must say so, and present evacuation output as decision support for
  officials, not an instruction to the public.
- This replaces the stage-2 gate "routing only after the spread model is validated", by Ayush's
  decision on 2026-11-16.

## 5. Burn-scar labels

dNBR (drop in Normalized Burn Ratio between pre-fire and post-fire Sentinel-2 scenes) with a
threshold, checked by eye for terrain shadow, snow melt and seasonal leaf drop. A U-Net is
considered only if thresholding fails.

## 6. Backend (proposals for the team)

| # | Decision | Choice |
|---|----------|--------|
| B1 | Where the model runs | Offline daily batch job writes a risk grid; FastAPI only serves it |
| B2 | Storage | Files (GeoTIFF, Parquet) while on localhost; PostGIS when hosted |
| B3 | SENTINEL heuristic | Kept as fallback and baseline until the ML forecast passes the quality bars |
| B4 | Model versioning | One folder per model version with a metadata file (data hashes, seed, versions, metrics) |
| B5 | Evacuation output | Labelled as precautionary decision support |

## 7. Not yet decided
- Forecast weather source for the live map.
- Fuel data: ECMWF fuel dataset (key saved, not yet downloaded); FSI raster (email not sent).
- Threat-zone spread rates.
- Second region.
- Map of forest divisions and ranges for patrol lists. District boundaries are downloaded
  (geoBoundaries 2021) and used meanwhile.

## 8. Results: model v20261205-1959 (trained 5 Dec 2026)

Code: ml/train.py. Model files, full report and reliability chart:
data/processed/uttarakhand/models/v20261205-1959/ (not in git).

### Setup
- Seasons: settings chosen on 2018-2021 -> 2022; final fit on 2018-2022 (819,890 rows,
  60,429 fire rows); calibration on 2023; test on 2024, 2025 and 2026, used once.
- LightGBM settings chosen: 15 leaves, at least 500 rows per leaf, all features per tree,
  579 trees, learning rate 0.05, seed 20261116.
- 33 features (config/uttarakhand.yaml, `model.features`); latitude and longitude only in
  the comparison model.
- Ranking scores use each model's raw score; probability scores use calibrated probabilities.
  95% ranges come from resampling whole days (200 times).

### Test seasons 2024-2026 together
Fire occurs on about 1 in 770 forest cell-days, so ranking by chance gives PR-AUC about 0.0013.

| Model | PR-AUC (95% range) | Fires in day's top 1% of cells | in top 5% | Best cost-loss value |
|---|---|---|---|---|
| Climatology | 0.004 (0.003-0.005) | 3% | 14% | 0.15 |
| Prototype heuristic | 0.004 (0.003-0.005) | 1% | 4% | 0.33 |
| Logistic regression | 0.019 (0.015-0.024) | 7% | 22% | 0.51 |
| **LightGBM** | **0.028 (0.023-0.033)** | **10%** | **30%** | **0.59** |
| LightGBM with location | 0.029 (0.024-0.034) | 11% | 30% | 0.59 |
| XGBoost | 0.028 (0.023-0.033) | 11% | 30% | 0.59 |

- LightGBM beats every baseline in each test season separately (2024, 2025, 2026); the 95%
  range of the PR-AUC gap stays above zero in every season.
- Top 5% capture by season: 2024 29%, 2025 37%, 2026 30%.
- Latitude/longitude add about 0.0005 PR-AUC. The product model leaves them out, because a
  model that memorises places transfers less well.
- XGBoost matches LightGBM (cross-check passed).

### Region test (M5)
| Tested on | Trained on the other division | Trained on the same division | Climatology |
|---|---|---|---|
| Kumaon | PR-AUC 0.026; top 5% 22% | 0.029; 24% | 0.005; 12% |
| Garhwal | 0.025; 31% | 0.025; 32% | 0.004; 17% |

A model trained on one division works almost as well on the other as that division's own model.

### Calibration (test seasons together)
| Predicted | Observed |
|---|---|
| 0.1-0.2% (mean 0.14%) | 0.16% |
| 1-2% (mean 1.35%) | 1.60% |
| 2-5% (mean 3.1%) | 4.3% |
| 5-10% (mean 8.1%) | 8.3% |
| above 10% (mean 10.7%) | 10.3% |

Probabilities run low, by up to about a third in the 2-5% band. The calibration season (2023)
was quiet and 2024 was severe. The highest probability given is 10.7%, because 2023 had no
riskier days to learn from. [mine: calibrating on several seasons may reduce this; not yet tested]

### Most important features (LightGBM, by gain)
Fires within about 2 km in the previous 7 days; lowest relative humidity; day of year;
elevation; tree cover; rain in the previous 90 days; rain in the previous 7 days; days since rain.

### Quality bars (section 3)
1. Beats all three baselines on held-out seasons and held-out region: **met**.
2. Calibrated probabilities: **partly met**; low in busy years (above).
3. Same inputs give the same map: **met** for training (fixed seed, tested); to be checked
   again in the daily website job.
4. Late or broken data feed shown on the map: **not yet**, website work.
5. Known limits printed on the product: **not yet**, website work.

### What this means
The forecast ranks risk far better than history or the prototype heuristic, but it is a
modest forecast: most fires still fall outside the top 5% of cells. It is suited to
ordering patrols, not to promising where fire will or will not happen. [mine]
