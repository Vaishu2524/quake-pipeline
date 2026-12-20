"""
Analytics: plate distance, 3 findings (statistical tests ke saath),
aftershock clustering (DBSCAN), aur M4.5+ forecast (baseline se compare).

Har function ek pandas DataFrame leta hai (db.py se aaya `quakes` table),
taaki dashboard aur tests dono same code use karein.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.cluster import DBSCAN
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, f1_score, precision_score, recall_score
from sklearn.neighbors import BallTree

EARTH_RADIUS_KM = 6371.0
PLATES = Path(__file__).parent / "data" / "plate_boundaries.json"
INDIA_BOX = {"lat": (5, 38), "lon": (65, 98)}   # India + Himalaya + Andaman ka rough box


# ================================================================ plates
def plate_boundary_lines() -> list[np.ndarray]:
    """Har plate boundary ek line hai: array of (lon, lat). Map pe draw karne ke liye."""
    feats = json.loads(PLATES.read_text())["features"]
    return [np.array(f["geometry"]["coordinates"]) for f in feats]


def _densify(line: np.ndarray, step_deg: float = 0.2) -> np.ndarray:
    """Line ke beech mein extra points daalo, taaki nearest-point distance accurate ho."""
    out = []
    for a, b in zip(line[:-1], line[1:]):
        n = max(1, int(np.ceil(np.abs(b - a).max() / step_deg)))
        out.append(a + (b - a) * np.linspace(0, 1, n, endpoint=False)[:, None])
    out.append(line[-1:])
    return np.vstack(out)


_TREE: BallTree | None = None


def _plate_tree() -> BallTree:
    """BallTree with haversine metric: 'sabse paas ka boundary point' O(log n) mein."""
    global _TREE
    if _TREE is None:
        pts = np.vstack([_densify(l) for l in plate_boundary_lines()])
        _TREE = BallTree(np.radians(pts[:, ::-1]), metric="haversine")  # (lat, lon) radians
    return _TREE


def distance_to_plate_km(lat: np.ndarray, lon: np.ndarray) -> np.ndarray:
    q = np.radians(np.column_stack([lat, lon]))
    dist, _ = _plate_tree().query(q, k=1)
    return dist[:, 0] * EARTH_RADIUS_KM


def add_features(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["time"] = pd.to_datetime(df["time"], utc=True)
    df["dist_to_plate_km"] = distance_to_plate_km(df["latitude"].values, df["longitude"].values)
    return df


# ================================================================ findings
@dataclass
class Finding:
    question: str
    answer: str
    evidence: dict


def finding_india_trend(df: pd.DataFrame) -> Finding:
    """Kya India region mein pichhle 12 mahine mein quakes pehle ke 12 mahine se zyada hue?"""
    box = df[df["latitude"].between(*INDIA_BOX["lat"]) & df["longitude"].between(*INDIA_BOX["lon"])]
    end = df["time"].max()
    recent = int((box["time"] > end - pd.Timedelta(days=365)).sum())
    prior = int(box["time"].between(end - pd.Timedelta(days=730), end - pd.Timedelta(days=365)).sum())
    # Do Poisson counts compare: conditional binomial test (recent | total) with p = 0.5
    n = recent + prior
    p_value = stats.binomtest(recent, n, 0.5).pvalue if n else 1.0
    change = (recent - prior) / prior * 100 if prior else float("nan")
    verdict = "significant" if p_value < 0.05 else "not significant"
    return Finding(
        "Kya India region mein earthquakes badh rahe hain?",
        f"Last 12 months: {recent} vs previous 12: {prior} ({change:+.1f}%). "
        f"Change statistically {verdict} (p = {p_value:.3f}).",
        {"recent": recent, "prior": prior, "change_pct": change, "p_value": p_value},
    )


def finding_plate_distance(df: pd.DataFrame) -> Finding:
    """Plate boundary ke kitne paas quakes hote hain, aur kya bade quakes zyada paas hote hain?"""
    near = float((df["dist_to_plate_km"] <= 100).mean() * 100)
    rho, p = stats.spearmanr(df["dist_to_plate_km"], df["mag"])
    big = df[df["mag"] >= 6]
    big_near = float((big["dist_to_plate_km"] <= 100).mean() * 100) if len(big) else float("nan")
    return Finding(
        "Earthquakes plate boundaries se kitni door hote hain?",
        f"{near:.1f}% events plate boundary ke 100 km ke andar hain; M6+ mein ye {big_near:.1f}% hai. "
        f"Distance vs magnitude Spearman rho = {rho:.3f} (p = {p:.3g}).",
        {"pct_within_100km": near, "pct_m6_within_100km": big_near, "spearman_rho": rho, "p_value": p},
    )


def finding_depth(df: pd.DataFrame) -> Finding:
    """Kya deep earthquakes (>70 km) ka magnitude shallow walon se alag hota hai?"""
    shallow = df.loc[df["depth"] <= 70, "mag"]
    deep = df.loc[df["depth"] > 70, "mag"]
    if len(shallow) < 5 or len(deep) < 5:
        return Finding("Deep vs shallow quakes ka magnitude", "Data kam hai.", {})
    u, p = stats.mannwhitneyu(deep, shallow, alternative="two-sided")
    return Finding(
        "Kya deep (>70 km) earthquakes shallow walon se bade hote hain?",
        f"Median magnitude: deep {deep.median():.2f} vs shallow {shallow.median():.2f}; "
        f"{len(deep) / len(df) * 100:.1f}% events deep hain. Mann-Whitney p = {p:.3g}.",
        {"median_deep": float(deep.median()), "median_shallow": float(shallow.median()), "p_value": p},
    )


def findings(df: pd.DataFrame) -> list[Finding]:
    return [finding_india_trend(df), finding_plate_distance(df), finding_depth(df)]


# ================================================================ clusters
def aftershock_clusters(df: pd.DataFrame, eps_km: float = 50, km_per_day: float = 10,
                        min_samples: int = 10) -> pd.DataFrame:
    """
    Spatio-temporal DBSCAN.
    Har event ko 3D point banao: (x km, y km, time * km_per_day).
    Matlab 1 din ka gap = 10 km ki doori. eps = 50 km  => 50 km aur ~5 din ke
    andar ke events "padosi" hain. Ghane groups = aftershock sequences.
    """
    lat0 = np.radians(df["latitude"].values)
    x = np.radians(df["longitude"].values) * np.cos(lat0) * EARTH_RADIUS_KM
    y = lat0 * EARTH_RADIUS_KM
    t = (df["time"] - df["time"].min()).dt.total_seconds().values / 86400 * km_per_day
    labels = DBSCAN(eps=eps_km, min_samples=min_samples).fit_predict(np.column_stack([x, y, t]))

    out = df.assign(cluster=labels)
    seq = (out[out["cluster"] >= 0]
           .sort_values("mag", ascending=False)
           .groupby("cluster")
           .agg(mainshock_time=("time", "first"), mainshock_mag=("mag", "first"),
                lat=("latitude", "first"), lon=("longitude", "first"),
                events=("id", "count"), start=("time", "min"), end=("time", "max")))
    seq["duration_days"] = (seq["end"] - seq["start"]).dt.total_seconds() / 86400
    return seq.sort_values("events", ascending=False).reset_index()


# ================================================================ forecast
CELL_DEG = 5
FEATURES = ["n_7d", "n_30d", "n_365d", "n45_30d", "n45_365d", "max_mag_30d", "mean_depth_365d", "dist_to_plate_km"]


def weekly_cell_table(df: pd.DataFrame) -> pd.DataFrame:
    """
    Duniya ko 5° x 5° cells mein baanto. Har (cell, week) ke liye:
      features = us hafte se PEHLE ka data (leakage nahi!)
      label    = agle 7 din mein us cell mein M4.5+ aaya ya nahi
    Sirf woh cells jinme kabhi koi event hua (baaki ocean / stable craton).
    """
    d = df.copy()
    d["cell"] = ((d["latitude"] // CELL_DEG).astype(int).astype(str) + "_" +
                 (d["longitude"] // CELL_DEG).astype(int).astype(str))
    weeks = pd.date_range(d["time"].min().floor("D") + pd.Timedelta(days=365),
                          d["time"].max().floor("D") - pd.Timedelta(days=7), freq="7D")
    day = 86400 * 10**9                      # 1 din, nanoseconds mein
    w_ns = weeks.as_unit("ns").asi8
    rows = []
    for cell, g in d.groupby("cell"):
        g = g.sort_values("time")
        t = g["time"].dt.as_unit("ns").astype("int64").values
        mag, depth = g["mag"].values, g["depth"].values
        big = np.concatenate([[0], np.cumsum(mag >= 4.5)])   # prefix sum: O(1) mein "kitne M4.5+ is window mein"
        lat_c = (int(cell.split("_")[0]) + 0.5) * CELL_DEG
        lon_c = (int(cell.split("_")[1]) + 0.5) * CELL_DEG
        dist = float(distance_to_plate_km(np.array([lat_c]), np.array([lon_c]))[0])
        # searchsorted: sorted time array mein window ke start/end index (binary search)
        i_now = np.searchsorted(t, w_ns)
        i_7, i_30, i_365 = (np.searchsorted(t, w_ns - k * day) for k in (7, 30, 365))
        i_next = np.searchsorted(t, w_ns + 7 * day)
        for j, w in enumerate(weeks):
            p30, p365 = slice(i_30[j], i_now[j]), slice(i_365[j], i_now[j])
            fut = mag[i_now[j]:i_next[j]]
            rows.append({
                "cell": cell, "week": w,
                "n_7d": int(i_now[j] - i_7[j]),
                "n_30d": int(i_now[j] - i_30[j]),
                "n_365d": int(i_now[j] - i_365[j]),
                "n45_30d": int(big[i_now[j]] - big[i_30[j]]),
                "n45_365d": int(big[i_now[j]] - big[i_365[j]]),
                "max_mag_30d": float(mag[p30].max()) if i_now[j] > i_30[j] else 0.0,
                "mean_depth_365d": float(depth[p365].mean()) if i_now[j] > i_365[j] else 0.0,
                "dist_to_plate_km": dist,
                "label": int((fut >= 4.5).any()),
            })
    return pd.DataFrame(rows)


def _best_threshold(y: np.ndarray, p: np.ndarray) -> float:
    grid = np.unique(np.quantile(p, np.linspace(0.5, 0.995, 60)))
    return float(max(grid, key=lambda t: f1_score(y, p >= t, zero_division=0)))


def forecast_eval(table: pd.DataFrame, test_frac: float = 0.25) -> dict:
    """
    Time-based split: pehle 75% hafte train, last 25% test (future ko past se predict).
    3 approaches compare:
      baseline : "historical rate" = har cell ka train period mein label=1 kitni baar hua
      logistic : log(features) pe logistic regression (simple, linear)
      boosting : HistGradientBoosting (trees, non-linear interactions pakadta hai)
    Threshold train data pe tune hota hai, test pe sirf evaluate.
    """
    weeks = np.sort(table["week"].unique())
    cut = weeks[int(len(weeks) * (1 - test_frac))]
    train, test = table[table["week"] < cut], table[table["week"] >= cut]
    y_tr, y_te = train["label"].values, test["label"].values

    rate = train.groupby("cell")["label"].mean()
    preds = {"baseline": (train["cell"].map(rate).values, test["cell"].map(rate).fillna(0).values)}

    lr = LogisticRegression(max_iter=3000).fit(np.log1p(train[FEATURES].values), y_tr)
    preds["logistic"] = (lr.predict_proba(np.log1p(train[FEATURES].values))[:, 1],
                         lr.predict_proba(np.log1p(test[FEATURES].values))[:, 1])

    gb = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.05, random_state=0).fit(train[FEATURES], y_tr)
    preds["boosting"] = (gb.predict_proba(train[FEATURES])[:, 1], gb.predict_proba(test[FEATURES])[:, 1])

    out = {"train_rows": len(train), "test_rows": len(test), "positive_rate_test": float(y_te.mean())}
    for name, (p_tr, p_te) in preds.items():
        t = _best_threshold(y_tr, p_tr)
        pred = p_te >= t
        out[name] = {"pr_auc": average_precision_score(y_te, p_te),
                     "f1": f1_score(y_te, pred, zero_division=0),
                     "precision": precision_score(y_te, pred, zero_division=0),
                     "recall": recall_score(y_te, pred, zero_division=0)}

    # Kaunsa feature kitna kaam ka? Ek feature shuffle karo, PR-AUC kitna gira = importance
    sample = test.sample(min(20000, len(test)), random_state=0)
    imp = permutation_importance(gb, sample[FEATURES], sample["label"], scoring="average_precision",
                                 n_repeats=3, random_state=0)
    out["importance"] = dict(zip(FEATURES, imp.importances_mean.round(4)))
    return out
