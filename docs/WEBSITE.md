# WEBSITE.md: Agnimarg website plan

Plan approved by Ayush on 2026-12-10 ("Start the website"), from the proposal of 2026-11-21.
[mine] = Claude's inference or estimate, not a measured or sourced fact.

---

## 1. Who it is for and what it does

Forest department staff and district officials in Uttarakhand. Runs on localhost first, hosted later.

| Page | Shows | Users can enter | Phase |
|---|---|---|---|
| Map (home) | Layers: fire history, latest detections, districts, villages, field reports; later risk forecast and patrol cells. A banner when data is late or missing | Filters: season, month, district, layers | A |
| History | Fire counts by season, month and district; cells that burn year after year | — | A |
| Field reports | Reports on the map and in a list | New report (place, time, size, optional photo); confirm or reject a satellite detection | A |
| About & limits | Data sources and required credits, known limits, map disclaimer | — | A |
| Forecast & patrol list | Tomorrow's fire probability per cell; ranked "patrol here first" list per district, downloadable | Patrol feedback: fire found / no fire / not reached | B |
| Evacuation | Precautionary threat zones, villages and roads inside them, route out | Evacuation request: pick a village or point, get the safest route to a shelter | C |

Phase B needs the daily forecast job and a forecast weather source (open decision 2).
Phase C needs threat-zone spread rates and disclaimer wording (open decision 5), a state-wide
road network and a list of shelters.

## 2. How it works (docs/MODEL.md, B1 and B2)

```
data/processed/uttarakhand/   --(integration/publish_web.py, run by hand or daily)-->   data/web/uttarakhand/
   grid, labels, districts,                                                                 small map-ready JSON files
   model outputs                                                                            + agnimarg.db (SQLite)
                                                                                                    |
                                                         backend/ (FastAPI) reads them  <-----------+
                                                                    |
                                                         frontend/ (HTML + JavaScript + Leaflet) in the browser
```

- The website never reads raw data or runs the model while someone waits. A publish step
  prepares small files in advance; the server only reads them.
- Everything users enter (field reports, later patrol feedback and evacuation requests) is
  saved in one SQLite database file, `data/web/agnimarg.db`, with who entered it and when.
  PostGIS replaces it when the site is hosted.
- `data/web/` is git-ignored, like the other data folders.
- One command still starts everything: `uvicorn backend.main:app --reload`.

## 3. Reuse of the team prototype

- Kept: FastAPI server, signed login tokens (`backend/auth.py`), audit log (`backend/audit.py`),
  rate limiting, Leaflet. All existing prototype API routes and their tests keep working.
- The prototype's one-page Nainital demo moves from `/` to `/demo/`, unchanged, so the review
  demo still runs. The new site takes `/`.
- The prototype heuristic stays as the labelled fallback until the forecast is live (MODEL.md, B3).
- Demo passwords stay written in the code for localhost only. They must be replaced (environment
  variables or a user table) before hosting; the site shows a warning while they are in use.

## 4. Phase A in detail

### 4.1 Publish step: `integration/publish_web.py`
Reads the processed data and writes to `data/web/uttarakhand/`:

| File | Content | Size estimate [mine] |
|---|---|---|
| `meta.json` | Region name, data dates (labels end 2026-06-28, weather end), build time, model version | < 1 KB |
| `districts.geojson` | 13 district outlines, simplified to about 100 m, with division | ~0.3 MB |
| `cells.json` | Every forest cell that burned at least once since 2018-04-01: id, district, the 4 corners of its 1 km square in latitude/longitude, fire days per season | ~2-4 MB |
| `history.json` | Fire cell-days by season x month x district, and the "repeat fire" cells (burned in 3 or more seasons) | ~50 KB |
| `detections.json` | Kept satellite detections from the most recent 30 days of data, with time, satellite, confidence and fire power | ~0.5 MB |
| `villages.json` | OpenStreetMap villages and towns in the state (name, point) | ~0.5 MB |

Labels end 2026-06-28, so "latest detections" are the last 30 days before that date until a
NASA FIRMS key is added; the page says so plainly.

### 4.2 Server: new file `backend/web_api.py`
Added to the existing app; existing routes unchanged.

| Route | Who | Does |
|---|---|---|
| `GET /api/v1/meta` | anyone | Data dates and freshness (drives the "data is late" banner) |
| `GET /api/v1/layers/{name}` | anyone | One of the published files above |
| `GET /api/v1/history` | anyone | History numbers, optionally for one district |
| `GET /api/v1/reports` | signed-in users | Field reports, newest first, filter by district and date |
| `POST /api/v1/reports` | field staff, officials | New field report (form with optional photo) |
| `POST /api/v1/reports/{id}/review` | officials | Mark a report checked or rejected, with a note |
| `GET /api/v1/reports/{id}/photo` | signed-in users | The report's photo |

Rules for a new report, checked on the server:
- Location inside Uttarakhand; time not in the future and not more than 30 days ago.
- Size: one of "spot (< 1 ha)", "small (1-10 ha)", "large (> 10 ha)", "unknown".
- Optional link to a satellite detection, with "confirmed" or "not a fire".
- Photo: JPEG or PNG only, at most 5 MB, saved under a random file name in
  `data/web/uploads/`; the user's file name is never used.
- Every report and review is written to the audit log.

Roles (extending `backend/auth.py`; existing demo users unchanged):
`field_staff` (can report), `official` (can report and review; the prototype's `authority`
counts as official), `viewer` (can look only).

### 4.3 Pages: `frontend/`
- `index.html` (map), `history.html`, `reports.html`, `about.html`, sharing one header and
  `site.css`; one small script per page. No build step.
- Libraries from a CDN at exact versions: Leaflet 1.9.4 (map, as in the prototype) and one
  exact Chart.js 4 release (charts), written into the pages.
- Base map: OpenStreetMap tiles, with the attribution OpenStreetMap requires. Needs internet.
- Every page shows: data dates, "decision support, not an instruction", and a link to
  About & limits.
- Map disclaimer on About: boundaries come from geoBoundaries (2011 state outline, 2021
  districts), not Survey of India, and are not authoritative. [Check India's map rules before
  any public release; see data/LICENCES.md.]

### 4.4 Tests
- Publish step: every burned forest cell appears exactly once; history totals equal the label
  totals; no file is written outside `data/web/`.
- API: layers and history load; posting a report needs a login; a viewer cannot post; a field
  staff member cannot review; reports outside the state, in the future or with a wrong file type
  are refused; photo file names are random; every report lands in the audit log.
- The existing prototype tests keep passing.

## 5. Not decided yet
- Forecast weather source (open decision 2), needed for phase B.
- Shelters for phase C: OpenStreetMap schools and hospitals as a starting list, editable by
  officials [suggestion].
- NASA FIRMS key for live detections (Ayush; saved in `.env`).
- Language: English only for now; Hindi later if the users need it [mine].
