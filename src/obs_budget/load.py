import csv
import json
from pathlib import Path

import duckdb

from . import config
from .generate import TABLES


def file_profile(path: Path) -> tuple[int, list[str]]:
    with path.open() as f:
        reader = csv.reader(f)
        header = next(reader)
        return sum(1 for _ in reader), header


def load(landing: Path = config.LANDING_DIR, db_path: Path = config.DUCKDB_PATH):
    with (landing / "_loads.csv").open() as f:
        loads = list(csv.DictReader(f))
    con = duckdb.connect(str(db_path))
    con.execute("CREATE SCHEMA IF NOT EXISTS raw")
    log_rows = []
    for load_row in loads:
        rows, columns = file_profile(landing / load_row["file"])
        log_rows.append(
            (
                int(load_row["load_id"]),
                load_row["table_name"],
                load_row["data_date"],
                load_row["file"],
                load_row["loaded_at"],
                rows,
                json.dumps(columns),
            )
        )
    con.execute(
        """
        CREATE OR REPLACE TABLE raw.load_log (
            load_id INTEGER, table_name VARCHAR, data_date DATE, file_name VARCHAR,
            loaded_at TIMESTAMP, row_count INTEGER, columns JSON
        )
        """
    )
    con.executemany("INSERT INTO raw.load_log VALUES (?, ?, ?, ?, ?, ?, ?)", log_rows)
    for table in TABLES:
        files = sorted({r["file"] for r in loads if r["table_name"] == table})
        paths = [str(landing / f) for f in files]
        # union_by_name keeps a renamed column as a new, mostly empty column,
        # which is what a warehouse does when a vendor changes a header.
        con.execute(
            f"""
            CREATE OR REPLACE TABLE raw.{table} AS
            SELECT r.* EXCLUDE (filename), l.loaded_at AS _loaded_at,
                l.load_id AS _load_id
            FROM read_csv(?, union_by_name = TRUE, filename = TRUE) AS r
            INNER JOIN raw.load_log AS l
                ON l.table_name = '{table}'
                AND r.filename = ? || '/' || l.file_name
            """,
            [paths, str(landing)],
        )
    counts = {
        t: con.execute(f"SELECT COUNT(*) FROM raw.{t}").fetchone()[0] for t in TABLES
    }
    con.close()
    return counts
