import os
import subprocess
from pathlib import Path

import pytest

from obs_budget import config
from obs_budget.generate import generate
from obs_budget.load import load


def dbt_build(db: Path, *args: str) -> None:
    env = {**os.environ, "OBS_DUCKDB_PATH": str(db)}
    subprocess.run(
        ["dbt", "build", "--profiles-dir", ".", "-q", *args],
        cwd=config.DBT_DIR,
        env=env,
        check=True,
    )


@pytest.fixture(scope="session")
def warehouse(tmp_path_factory) -> dict:
    root = tmp_path_factory.mktemp("wh")
    landing, db, notes = root / "landing", root / "test.duckdb", root / "notes.jsonl"
    notes.touch()
    (root / "runs.jsonl").touch()
    generate(landing, fault_log=root / "fault_log.csv")
    load(landing, db)
    vars_ = f"{{notes_path: '{notes}', runs_path: '{root / 'runs.jsonl'}'}}"
    dbt_build(db, "--vars", vars_)
    return {"root": root, "landing": landing, "db": db, "notes": notes, "vars": vars_}
