"""
sql/ folder ki saari queries chalao aur result print karo.

    python run_queries.py              # saari queries
    python run_queries.py 04           # sirf 04_*.sql
"""

import sys
from pathlib import Path

import db

SQL_DIR = Path(__file__).parent / "sql"


def run_all(pattern: str = "") -> dict:
    con = db.connect()
    results = {}
    for path in sorted(SQL_DIR.glob(f"{pattern}*.sql")):
        results[path.stem] = con.execute(path.read_text()).df()
    return results


if __name__ == "__main__":
    for name, df in run_all(sys.argv[1] if len(sys.argv) > 1 else "").items():
        print(f"\n=== {name} ===")
        print(df.head(15).to_string(index=False))
