"""Daily data-quality gate: koi problem mile to exit code 1 (GitHub Action fail ho jayega, kharab data commit nahi hoga)."""

import sys

from run_queries import run_all

row = run_all("10")["10_data_quality"].iloc[0]
problems = {k: int(v) for k, v in row.items() if k != "total_rows" and v}
print(f"rows: {int(row['total_rows']):,} | problems: {problems or 'none'}")
sys.exit(1 if problems else 0)
