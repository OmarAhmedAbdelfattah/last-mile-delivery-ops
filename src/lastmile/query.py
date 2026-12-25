"""Runs the analysis SQL in sql/ against the Parquet marts with DuckDB."""

from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[2]


def run_sql(name: str):
    con = duckdb.connect()
    con.execute(f"set file_search_path = '{ROOT.as_posix()}'")
    return con.execute((ROOT / "sql" / name).read_text()).df()
