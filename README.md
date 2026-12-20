# Earthquake Data Pipeline

A daily, self-updating pipeline for global earthquake data. It pulls events from the USGS feed, cleans them, stores them as monthly Parquet files and queries them with DuckDB. A Streamlit dashboard shows a map with tectonic plate boundaries, trends, three statistically tested findings, aftershock sequences and a 7-day M4.5+ forecast that is compared against a baseline.

**Live dashboard:** `[add Streamlit Cloud link]`  ·  **Demo GIF:** `[add]`

![tests](https://github.com/Vaishu2524/quake-pipeline/actions/workflows/ci.yml/badge.svg)

## Architecture

```mermaid
flowchart LR
    A[USGS FDSN API] -->|daily GitHub Action| B[ingest.py<br/>fetch, clean, dedupe]
    B --> C[(data/events/YYYY-MM.parquet)]
    C --> Q{check_quality.py}
    Q -->|pass| G[git commit]
    C --> D[DuckDB view: quakes]
    D --> S[sql/ 10 queries]
    D --> AN[analytics.py<br/>plate distance, tests,<br/>DBSCAN, forecast]
    S --> UI[Streamlit dashboard]
    AN --> UI
```

## Numbers

Fill this table in from your own run. Every number is printed by `ingest.py`, `check_quality.py` or the dashboard.

| Metric | Value |
| --- | --- |
| Events stored (M2.5+, 5 years) | `[N]` |
| New events per day (average) | `[n]` |
| Daily pipeline runtime | `[s]` |
| Automated tests | 22 |
| Data-quality checks per run | 4 (duplicates, nulls, coordinates, depth) |
| Events within 100 km of a plate boundary | `[x]%` |
| Aftershock sequences detected | `[k]` |
| Forecast PR-AUC, baseline vs model | `[b]` vs `[m]` |

## Run it

```bash
pip install -r requirements.txt
python ingest.py --backfill-years 5     # first time: about 5 years of data
python ingest.py --sample               # or: synthetic data, no internet needed
python run_queries.py                   # the 10 SQL analyses
streamlit run app.py                    # dashboard
python -m pytest -q                     # tests
```

To run it every day automatically, push the repo to GitHub, go to **Actions**, open **daily-ingest** and choose **Run workflow** with `backfill_years = 5` once. After that it runs by itself every day.

## Design decisions

- **Monthly Parquet files in git instead of a database server.** The data stays small (a few MB per year at M2.5+), it costs nothing, and every daily change can be seen in git history. DuckDB queries the files directly. Trade-off: this does not scale to very large data. At that size I would move to object storage plus a warehouse.
- **Idempotent loads.** Each event is merged by `id` and the latest version is kept, because USGS sometimes revises magnitudes. Re-running a day gives the same result, which makes retries and backfills safe.
- **Time-based split for the forecast.** Training uses past weeks and testing uses future weeks, so the model never learns from the future. Features are built only from data before the forecast week, and a test checks this.
- **Baseline first.** Earthquakes are hard to predict, so the honest question is whether recent activity beats the historical rate of each cell. The dashboard shows both side by side.

## Known limitations

- The catalog is not uniform: USGS reports small events densely in the US and mostly M4+ elsewhere.
- The forecast is a statistics exercise, not a hazard model.
- DBSCAN parameters (50 km, 10 km per day) are fixed rather than tuned for each region.

## Data and credits

- Earthquakes: [USGS Earthquake Catalog](https://earthquake.usgs.gov/fdsnws/event/1/) (public domain).
- Plate boundaries: Bird, P. (2003), *An updated digital model of plate boundaries*, G³ 4(3), 1027, using the GeoJSON from [fraxen/tectonicplates](https://github.com/fraxen/tectonicplates) under the ODC Attribution License.
