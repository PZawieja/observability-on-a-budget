import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from itertools import groupby
from pathlib import Path

import duckdb

from . import config
from .cache import Note, NoteCache, cache_key
from .client import build_params
from .cost import cost_usd
from .prompts import Prompt

ALERT_COLUMNS = [
    "alert_id",
    "data_date",
    "relation_name",
    "monitor",
    "metric_name",
    "observed",
    "baseline_median",
    "expected_low",
    "expected_high",
    "z_score",
    "detail",
    "upstream_failing",
    "downstream_dependents",
    "historical_false_positive_rate",
    "recent_same_alert_count",
    "severity",
    "action",
]


@dataclass(frozen=True)
class Day:
    data_date: str
    payload_json: str
    alert_ids: tuple[str, ...]

    @property
    def payload_hash(self) -> str:
        return hashlib.sha256(self.payload_json.encode()).hexdigest()


@dataclass
class Plan:
    prompt: Prompt
    days: list[Day]
    to_send: list[Day]
    estimated_usd: float

    @property
    def cached(self) -> int:
        return len(self.days) - len(self.to_send)


@dataclass(frozen=True)
class RunRecord:
    run_id: str
    prompt_version: str
    prompt_hash: str
    model: str
    mode: str
    batch_id: str | None
    days_seen: int
    days_cached: int
    days_sent: int
    days_succeeded: int
    days_errored: int
    alerts_sent: int
    input_tokens: int
    output_tokens: int
    cost_usd: float
    started_at: str
    finished_at: str


def alert_payload(row: dict) -> dict:
    # Only what an on-call engineer would see; the fault labels stay out.
    return {
        "alert_id": row["alert_id"],
        "table": row["relation_name"],
        "monitor": row["monitor"],
        "metric": row["metric_name"],
        "observed": row["observed"],
        "baseline_median": row["baseline_median"],
        "expected_range": [row["expected_low"], row["expected_high"]],
        "z_score": row["z_score"],
        "detail": row["detail"],
        "upstream_failing": list(row["upstream_failing"]),
        "downstream_dependents": row["downstream_dependents"],
        "historical_false_positive_rate": row["historical_false_positive_rate"],
        "recent_same_alert_count": row["recent_same_alert_count"],
        "rule_severity": row["severity"],
        "rule_action": row["action"],
    }


def day_payload(day: date, rows: list[dict]) -> Day:
    payload = {
        "data_date": day.isoformat(),
        "weekday": day.strftime("%A"),
        "day_of_month": day.day,
        "alerts": [alert_payload(r) for r in rows],
    }
    return Day(
        day.isoformat(),
        json.dumps(payload, sort_keys=True, separators=(",", ":")),
        tuple(r["alert_id"] for r in rows),
    )


def load_days(db_path: Path = config.DUCKDB_PATH) -> list[Day]:
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        rows = con.execute(
            f"SELECT {', '.join(ALERT_COLUMNS)} FROM monitoring.fct_alerts "
            "ORDER BY data_date, alert_id"
        ).fetchall()
    finally:
        con.close()
    dicts = [dict(zip(ALERT_COLUMNS, r, strict=True)) for r in rows]
    return [
        day_payload(day, list(group))
        for day, group in groupby(dicts, key=lambda r: r["data_date"])
    ]


def estimate_cost(prompt: Prompt, days: list[Day]) -> float:
    chars = sum(len(prompt.system) + len(d.payload_json) for d in days)
    input_tokens = int(chars / 3.0) + 300 * len(days)
    output_tokens = sum(230 * len(d.alert_ids) + 40 for d in days)
    return cost_usd(prompt.model, input_tokens, output_tokens, batch=True)


def make_plan(prompt: Prompt, days: list[Day], cache: NoteCache) -> Plan:
    cache.check_drift(prompt.version, prompt.prompt_hash, prompt.model)
    to_send = [
        d
        for d in days
        if cache_key(d.payload_hash, prompt.prompt_hash, prompt.model) not in cache
    ]
    return Plan(prompt, days, to_send, estimate_cost(prompt, to_send))


def now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def execute(
    plan: Plan, client, cache: NoteCache, runs_path: Path, log=print
) -> RunRecord | None:
    if not plan.to_send:
        return None
    prompt, started = plan.prompt, now()
    run_id = f"{started.replace('-', '').replace(':', '')}-{prompt.version}"
    by_id = {d.payload_hash: d for d in plan.to_send}
    requests = {h: build_params(prompt, d.payload_json) for h, d in by_id.items()}
    batch_id, results = client.run(requests, log=log)
    notes, succeeded = [], 0
    for r in results:
        if r.status != "succeeded":
            log(f"  {by_id[r.custom_id].data_date}: {r.status} {r.error or ''}")
            continue
        succeeded += 1
        day = by_id[r.custom_id]
        key = cache_key(r.custom_id, prompt.prompt_hash, prompt.model)
        notes += [
            Note(
                cache_key=key,
                run_id=run_id,
                data_date=day.data_date,
                prompt_version=prompt.version,
                prompt_hash=prompt.prompt_hash,
                model=prompt.model,
                created_at=started,
                **n,
            )
            for n in r.notes
        ]
    cache.append(notes)
    tokens_in = sum(r.input_tokens for r in results)
    tokens_out = sum(r.output_tokens for r in results)
    record = RunRecord(
        run_id=run_id,
        prompt_version=prompt.version,
        prompt_hash=prompt.prompt_hash,
        model=prompt.model,
        mode=client.mode,
        batch_id=batch_id,
        days_seen=len(plan.days),
        days_cached=plan.cached,
        days_sent=len(plan.to_send),
        days_succeeded=succeeded,
        days_errored=len(plan.to_send) - succeeded,
        alerts_sent=sum(len(d.alert_ids) for d in plan.to_send),
        input_tokens=tokens_in,
        output_tokens=tokens_out,
        cost_usd=cost_usd(prompt.model, tokens_in, tokens_out, client.mode == "batch"),
        started_at=started,
        finished_at=now(),
    )
    runs_path.parent.mkdir(parents=True, exist_ok=True)
    with runs_path.open("a") as f:
        f.write(json.dumps(asdict(record), sort_keys=True) + "\n")
    return record
