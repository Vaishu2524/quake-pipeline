"""
Offline synthetic earthquake data (internet ke bina demo / tests ke liye).

Real duniya jaisa banane ke liye:
  * events plate boundaries ke paas hote hain (boundary vertices + noise)
  * magnitude Gutenberg-Richter law follow karta hai (bade quakes kam hote hain)
  * kuch bade quakes ke baad aftershock sequence (Omori law jaisa, time ke saath kam)
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

PLATES = Path(__file__).parent / "data" / "plate_boundaries.json"


def _boundary_points() -> np.ndarray:
    feats = json.loads(PLATES.read_text())["features"]
    pts = [c for f in feats for c in f["geometry"]["coordinates"]]
    return np.array(pts)  # (lon, lat)


def make_sample(n_background: int = 15000, years: int = 3, seed: int = 7) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    pts = _boundary_points()
    end = pd.Timestamp.now(tz="UTC").floor("D")
    start = end - pd.Timedelta(days=365 * years)
    span = (end - start).total_seconds()

    # background seismicity near plate boundaries
    idx = rng.integers(0, len(pts), n_background)
    lon = pts[idx, 0] + rng.normal(0, 1.2, n_background)
    lat = pts[idx, 1] + rng.normal(0, 1.2, n_background)
    # Gutenberg-Richter with b=1: P(M > m) ~ 10^-(m - m_min).
    # USGS global catalog mein US ke bahar zyadatar sirf M4+ report hote hain,
    # isliye 75% events ka m_min 4.0 rakha, baaki (US jaisa dense network) 2.5.
    m_min = np.where(rng.random(n_background) < 0.75, 4.0, 2.5)
    mag = m_min + rng.exponential(1 / np.log(10), n_background)
    depth = np.where(rng.random(n_background) < 0.85,
                     rng.gamma(2, 12, n_background), rng.uniform(70, 650, n_background))
    t = start + pd.to_timedelta(rng.uniform(0, span, n_background), unit="s")
    rows = [pd.DataFrame({"time": t, "latitude": lat, "longitude": lon, "depth": depth, "mag": mag})]

    # aftershock sequences after the biggest background events
    big = np.argsort(mag)[-25:]
    for i in big:
        mag[i] = max(mag[i], 6.0 + rng.random())
        k = int(rng.integers(30, 120))
        dt_days = rng.pareto(1.1, k) * 0.5             # Omori-like: most within days
        rows.append(pd.DataFrame({
            "time": t[i] + pd.to_timedelta(np.minimum(dt_days, 60), unit="D"),
            "latitude": lat[i] + rng.normal(0, 0.25, k),
            "longitude": lon[i] + rng.normal(0, 0.25, k),
            "depth": np.clip(depth[i] + rng.normal(0, 5, k), 0, None),
            "mag": np.minimum(2.5 + rng.exponential(0.5, k), mag[i] - 0.5),
        }))
    rows[0]["mag"] = mag

    df = pd.concat(rows, ignore_index=True)
    df = df[(df["time"] < end) & df["latitude"].between(-89, 89)]
    df["longitude"] = ((df["longitude"] + 180) % 360) - 180
    df["mag"] = df["mag"].round(1)
    df["depth"] = df["depth"].round(1)
    df["id"] = [f"sample{i:06d}" for i in range(len(df))]
    df["magType"] = "ml"
    df["place"] = "synthetic"
    df["type"] = "earthquake"
    df["time"] = df["time"].dt.strftime("%Y-%m-%dT%H:%M:%S.000Z")
    return df.reset_index(drop=True)
