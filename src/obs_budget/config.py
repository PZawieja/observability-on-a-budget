import os
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DBT_DIR = ROOT / "warehouse" / "dbt"
DUCKDB_PATH = Path(os.environ.get("OBS_DUCKDB_PATH", DBT_DIR / "ledgerkite.duckdb"))
LANDING_DIR = ROOT / "landing"
FAULT_LOG_PATH = DBT_DIR / "seeds" / "fault_log.csv"
PROMPTS_PATH = ROOT / "prompts" / "triage_notes.yml"
NOTES_PATH = ROOT / "triage" / "notes.jsonl"
RUNS_PATH = ROOT / "triage" / "runs.jsonl"
BASELINE_PATH = ROOT / "eval" / "baseline.json"
REPORT_DIR = ROOT / "report"

START = date(2026, 7, 28)
MONITOR_START = date(2026, 8, 27)
TUNING_END = date(2026, 10, 25)
END = date(2026, 11, 24)

MAX_TOKENS = 4000
POLL_SECONDS = 15
DEFAULT_MAX_COST_USD = 1.00
