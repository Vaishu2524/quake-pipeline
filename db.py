"""
DuckDB connection: monthly Parquet files ko ek `quakes` table ki tarah dikhao.

DuckDB ek "in-process" analytical database hai (SQLite jaisa, par analytics
ke liye fast, columnar). Server chalane ki zaroorat nahi.
"""

from pathlib import Path

import duckdb

EVENTS_GLOB = str(Path(__file__).parent / "data" / "events" / "*.parquet")


def connect(events_glob: str = EVENTS_GLOB) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()  # in-memory; data Parquet files mein hi rehta hai
    con.execute("SET TimeZone = 'UTC'")  # USGS times UTC mein hain; sab jagah UTC rakho
    con.execute(f"CREATE VIEW quakes AS SELECT * FROM read_parquet('{events_glob}')")
    return con
