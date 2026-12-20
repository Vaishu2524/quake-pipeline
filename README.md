# Earthquake Data Pipeline

A daily, self-updating pipeline for global earthquake data. It pulls events from the USGS feed, cleans them, stores them as monthly Parquet files and queries them with DuckDB. A Streamlit dashboard shows a map with tectonic plate boundaries, trends, three statistically tested findings, aftershock sequences and a 7-day M4.5+ forecast that is compared against a baseline.

**Dashboard:** `streamlit run app.py`. It has 6 tabs: map with plate boundaries, trends, findings, aftershocks, forecast and SQL.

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

These come from real USGS data: M2.5+ worldwide, 1 Jan 2022 to 20 Dec 2026.

| Metric | Value |
| --- | --- |
| Events stored | **136,469** (60 monthly Parquet files, 7 MB) |
| Average events per day | **75** |
| 5-year backfill, whole GitHub Action | **1 min 28 s** |
| Automated tests | **23** |
| Data-quality checks per run | 4 (duplicates, nulls, coordinates, depth), with **0 problems** |
| Events within 100 km of a plate boundary | **55.1%** (M6+: **66.8%**) |
| Aftershock sequences detected (DBSCAN) | **703** (largest: the M8.8 Kamchatka earthquake of 29 Jul 2025, with 3,003 events over 85 days) |
| 7-day M4.5+ forecast, PR-AUC on the last 25% of weeks | baseline **0.547**, logistic **0.558**, gradient boosting **0.562** |

### Findings (statistically tested)

1. **India region:** the last 12 months had 598 events against 794 in the previous 12, a **24.7% fall** that is statistically significant (binomial test, p < 0.001).
2. **Plate boundaries:** the closer an event is to a boundary, the larger it tends to be (Spearman rho = **-0.32**). 66.8% of M6+ events lie within 100 km of a boundary.
3. **Depth:** deep events (more than 70 km) have a higher median magnitude, **4.3 against 4.1** (Mann-Whitney p < 0.001). Part of this is catalog bias: small deep events are detected less often.

### Forecast: what worked

My first model, logistic regression on recent-activity counts, **lost to the baseline** (PR-AUC 0.46 against 0.55). Adding *leak-free* history features improved it. These are the counts of M4.5+ events in the cell over the past 30 and 365 days, built from data before the forecast week only. With them gradient boosting **beats the baseline (0.562 against 0.547)**. Permutation importance shows that most of the signal comes from long-term M4.5+ history and average depth. Short-term clustering in the past 7 days adds little at weekly 5-degree resolution.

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
- **Baseline first.** Earthquakes are hard to predict, so the honest question is whether a model beats each cell's historical rate. The dashboard shows the baseline, logistic regression and gradient boosting side by side.

## Known limitations

- The catalog is not uniform: USGS reports small events densely in the US and mostly M4+ elsewhere.
- The forecast is a statistics exercise, not a hazard model.
- DBSCAN parameters (50 km, 10 km per day) are fixed rather than tuned for each region. In areas with constant activity, such as Puerto Rico, they chain events into one long "sequence" (440 days).

## Data and credits

- Earthquakes: [USGS Earthquake Catalog](https://earthquake.usgs.gov/fdsnws/event/1/) (public domain).
- Plate boundaries: Bird, P. (2003), *An updated digital model of plate boundaries*, G³ 4(3), 1027, using the GeoJSON from [fraxen/tectonicplates](https://github.com/fraxen/tectonicplates) under the ODC Attribution License.
