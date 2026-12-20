"""
Ingest: USGS se earthquake data laao -> saaf karo -> monthly Parquet files mein save karo.

Storage design ("git scraping" pattern):
    data/events/2026-12.parquet, data/events/2026-11.parquet, ...
Har mahine ki ek file. GitHub Actions roz naya data laata hai, sirf current
mahine ki file badalti hai, aur woh repo mein commit ho jaati hai. DuckDB in
files ko seedha query karta hai (db.py dekho), alag database server ki zaroorat nahi.

Usage:
    python ingest.py                     # pichhle 3 din (daily job yahi chalata hai)
    python ingest.py --days 30           # pichhle 30 din
    python ingest.py --backfill-years 5  # pichhle 5 saal, mahine-mahine karke
    python ingest.py --sample            # internet ke bina synthetic demo data
"""

from __future__ import annotations

import argparse
import io
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import requests

USGS_URL = "https://earthquake.usgs.gov/fdsnws/event/1/query"
EVENTS_DIR = Path(__file__).parent / "data" / "events"
MIN_MAG = 2.5

KEEP = ["id", "time", "latitude", "longitude", "depth", "mag", "magType", "place", "type"]


# ---------------------------------------------------------------- extract
def fetch(start: datetime, end: datetime, retries: int = 3) -> pd.DataFrame:
    """USGS FDSN API se ek time window ka CSV laao. Network error pe retry karo."""
    params = {
        "format": "csv",
        "starttime": start.strftime("%Y-%m-%dT%H:%M:%S"),
        "endtime": end.strftime("%Y-%m-%dT%H:%M:%S"),
        "minmagnitude": MIN_MAG,
        "orderby": "time-asc",
    }
    for attempt in range(1, retries + 1):
        try:
            resp = requests.get(USGS_URL, params=params, timeout=90)
            resp.raise_for_status()
            if not resp.text.strip():
                return pd.DataFrame(columns=KEEP)
            return pd.read_csv(io.StringIO(resp.text))
        except requests.RequestException:
            if attempt == retries:
                raise
            time.sleep(2 ** attempt)  # exponential backoff: 2s, 4s
    raise RuntimeError("unreachable")


# ---------------------------------------------------------------- transform
def clean(df: pd.DataFrame) -> pd.DataFrame:
    """Kaam ke columns, sahi types, kharab / duplicate rows hatao."""
    if df.empty:
        return pd.DataFrame(columns=KEEP)
    df = df[KEEP].copy()
    df = df[df["type"] == "earthquake"]                       # quarry blast, explosion hatao
    df["time"] = pd.to_datetime(df["time"], utc=True, format="ISO8601")
    df = df.dropna(subset=["mag", "latitude", "longitude", "time"])
    df = df[df["latitude"].between(-90, 90) & df["longitude"].between(-180, 180)]
    df["depth"] = df["depth"].clip(lower=0)                   # kabhi kabhi -1 km aata hai
    df = df.drop_duplicates(subset="id", keep="last")
    return df.reset_index(drop=True)


# ---------------------------------------------------------------- load
def save(df: pd.DataFrame, events_dir: Path = EVENTS_DIR) -> int:
    """
    Har mahine ki Parquet file mein merge karo. Same `id` dobara aaye to
    naya version rakho (USGS kabhi kabhi magnitude update karta hai).
    Idempotent: same data do baar save karo, result same rahega.
    Returns: kitne NAYE events add hue.
    """
    events_dir.mkdir(parents=True, exist_ok=True)
    if df.empty:
        return 0
    added = 0
    month_key = df["time"].dt.strftime("%Y-%m")
    for month, part in df.groupby(month_key):
        path = events_dir / f"{month}.parquet"
        if path.exists():
            old = pd.read_parquet(path)
            added += int((~part["id"].isin(old["id"])).sum())
            merged = pd.concat([old, part]).drop_duplicates(subset="id", keep="last")
        else:
            added += len(part)
            merged = part
        merged.sort_values("time").to_parquet(path, index=False)
    return added


def run(start: datetime, end: datetime, events_dir: Path = EVENTS_DIR) -> dict:
    raw = fetch(start, end)
    df = clean(raw)
    added = save(df, events_dir)
    return {"fetched": len(raw), "clean": len(df), "added": added}


def month_windows(start: datetime, end: datetime):
    """[start, end) ko mahine-mahine ke tukdon mein todo (USGS ek query mein max 20k events deta hai)."""
    cur = start
    while cur < end:
        nxt = (cur.replace(day=1) + timedelta(days=32)).replace(day=1)
        yield cur, min(nxt, end)
        cur = nxt


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--days", type=int, default=3)
    p.add_argument("--backfill-years", type=int, default=0)
    p.add_argument("--sample", action="store_true", help="offline synthetic data")
    args = p.parse_args()

    if args.sample:
        from sample_data import make_sample
        added = save(clean(make_sample()))
        print(f"sample data: {added} events written to {EVENTS_DIR}")
        return

    end = datetime.now(timezone.utc)
    if args.backfill_years:
        start = end.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
        start = start.replace(year=end.year - args.backfill_years + 1)
        total = 0
        for s, e in month_windows(start, end):
            stats = run(s, e)
            total += stats["added"]
            print(f"{s:%Y-%m}: {stats}")
        print(f"backfill done, {total} new events")
    else:
        stats = run(end - timedelta(days=args.days), end)
        print(f"USGS se aaye: {stats['fetched']} | saaf ke baad: {stats['clean']} | naye: {stats['added']}")


if __name__ == "__main__":
    main()
