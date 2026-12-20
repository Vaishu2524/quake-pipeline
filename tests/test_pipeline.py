import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import analytics as a  # noqa: E402
import db  # noqa: E402
import ingest  # noqa: E402
from run_queries import SQL_DIR  # noqa: E402

RAW = pd.DataFrame({
    "time": ["2026-12-20T10:00:00.000Z", "2026-12-20T11:00:00.000Z", "2026-12-20T11:00:00.000Z",
             "2026-12-20T12:00:00.000Z", "2026-12-20T13:00:00.000Z", "2026-11-30T09:00:00.000Z"],
    "latitude": [35.1, 28.1, 28.1, 30.0, None, 10.0],
    "longitude": [139.2, 84.2, 84.2, -100.0, 5.0, 95.0],
    "depth": [10, 15, 15, 0, 5, -1.0],
    "mag": [4.5, 3.1, 3.1, 2.6, None, 5.0],
    "magType": ["mb", "ml", "ml", "ml", "ml", "mb"],
    "place": ["Japan", "Nepal", "Nepal", "Texas", "x", "Andaman"],
    "type": ["earthquake", "earthquake", "earthquake", "quarry blast", "earthquake", "earthquake"],
    "id": ["a1", "a2", "a2", "a3", "a4", "a5"],
    "net": ["us"] * 6,
})


# ---------------------------------------------------------------- ingest
def test_clean_removes_bad_rows():
    df = ingest.clean(RAW)
    assert set(df["id"]) == {"a1", "a2", "a5"}          # duplicate, blast, null hata
    assert df["depth"].min() >= 0                         # -1 km clip hua
    assert str(df["time"].dt.tz) == "UTC"


def test_clean_empty():
    assert ingest.clean(pd.DataFrame()).empty


def test_save_is_idempotent_and_partitions_by_month(tmp_path):
    df = ingest.clean(RAW)
    assert ingest.save(df, tmp_path) == 3
    assert ingest.save(df, tmp_path) == 0                 # dobara chalao: kuch naya nahi
    assert sorted(p.name for p in tmp_path.glob("*.parquet")) == ["2026-11.parquet", "2026-12.parquet"]


def test_save_keeps_latest_version(tmp_path):
    df = ingest.clean(RAW)
    ingest.save(df, tmp_path)
    updated = df[df["id"] == "a1"].assign(mag=4.9)        # USGS ne magnitude revise kiya
    ingest.save(updated, tmp_path)
    con = db.connect(str(tmp_path / "*.parquet"))
    assert con.execute("SELECT mag FROM quakes WHERE id = 'a1'").fetchall()[0][0] == 4.9
    assert con.execute("SELECT COUNT(*) FROM quakes").fetchall()[0][0] == 3


def test_month_windows_cover_range_without_gaps():
    s, e = pd.Timestamp("2025-01-15", tz="UTC"), pd.Timestamp("2025-04-03", tz="UTC")
    w = list(ingest.month_windows(s, e))
    assert w[0][0] == s and w[-1][1] == e
    assert all(w[i][1] == w[i + 1][0] for i in range(len(w) - 1))


# ---------------------------------------------------------------- analytics
def test_distance_zero_on_a_boundary_vertex():
    line = a.plate_boundary_lines()[0]
    lon, lat = line[0]
    assert a.distance_to_plate_km(np.array([lat]), np.array([lon]))[0] < 1


def test_distance_far_from_boundaries():
    # Central Australia: stable craton, nearest boundary 1000+ km door
    assert a.distance_to_plate_km(np.array([-25.0]), np.array([134.0]))[0] > 1000


def _toy_catalog():
    rng = np.random.default_rng(0)
    t0 = pd.Timestamp("2024-01-01", tz="UTC")
    bg = pd.DataFrame({
        "time": t0 + pd.to_timedelta(rng.uniform(0, 730, 600), unit="D"),
        "latitude": rng.uniform(-40, 40, 600), "longitude": rng.uniform(-170, 170, 600),
        "depth": rng.uniform(0, 100, 600), "mag": 2.5 + rng.exponential(0.6, 600),
    })
    seq = pd.DataFrame({   # ek aftershock sequence: 40 events, 2 din, 20 km ke andar
        "time": t0 + pd.Timedelta(days=300) + pd.to_timedelta(rng.uniform(0, 2, 40), unit="D"),
        "latitude": 35 + rng.normal(0, 0.1, 40), "longitude": 140 + rng.normal(0, 0.1, 40),
        "depth": 10.0, "mag": np.r_[7.0, 3 + rng.random(39)],
    })
    df = pd.concat([bg, seq], ignore_index=True)
    df["id"] = [f"e{i}" for i in range(len(df))]
    df["place"] = "toy"
    return a.add_features(df)


def test_dbscan_finds_the_planted_sequence():
    seq = a.aftershock_clusters(_toy_catalog())
    assert len(seq) >= 1
    top = seq.iloc[0]
    assert top["mainshock_mag"] == 7.0 and top["events"] >= 35


def test_findings_return_three_answers():
    out = a.findings(_toy_catalog())
    assert len(out) == 3 and all(f.answer for f in out)


def test_forecast_history_features_count_big_events():
    df = _toy_catalog()
    tab = a.weekly_cell_table(df)
    assert (tab["n45_365d"] <= tab["n_365d"]).all() and (tab["n45_30d"] <= tab["n_30d"]).all()


def test_forecast_table_has_no_future_leakage():
    df = _toy_catalog()
    tab = a.weekly_cell_table(df)
    row = tab.iloc[len(tab) // 2]
    cell_events = df[((df["latitude"] // 5).astype(int).astype(str) + "_" +
                      (df["longitude"] // 5).astype(int).astype(str)) == row["cell"]]
    past = cell_events[(cell_events["time"] < row["week"]) &
                       (cell_events["time"] >= row["week"] - pd.Timedelta(days=365))]
    assert row["n_365d"] == len(past)                     # sirf past data features mein


def test_forecast_eval_outputs_metrics():
    df = _toy_catalog()
    r = a.forecast_eval(a.weekly_cell_table(df))
    for k in ("baseline", "logistic", "boosting"):
        assert {"pr_auc", "f1", "precision", "recall"} <= set(r[k])


# ---------------------------------------------------------------- sql
@pytest.mark.parametrize("path", sorted(SQL_DIR.glob("*.sql")), ids=lambda p: p.stem)
def test_every_sql_query_runs(tmp_path, path):
    ingest.save(ingest.clean(RAW), tmp_path)
    con = db.connect(str(tmp_path / "*.parquet"))
    con.execute(path.read_text()).df()


def test_data_quality_query_is_clean(tmp_path):
    ingest.save(ingest.clean(RAW), tmp_path)
    con = db.connect(str(tmp_path / "*.parquet"))
    row = con.execute((SQL_DIR / "10_data_quality.sql").read_text()).df().iloc[0]
    assert row["duplicate_ids"] == 0 and row["null_core_fields"] == 0 and row["negative_depth"] == 0
