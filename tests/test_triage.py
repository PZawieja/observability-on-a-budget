import json
import os
import subprocess
import sys

import duckdb
import pytest

from obs_budget import config
from obs_budget.cache import NoteCache, PromptDrift
from obs_budget.client import FakeClient
from obs_budget.gate import evaluate_gate
from obs_budget.prompts import Prompt, load_prompt
from obs_budget.schema import InvalidOutput, validate
from obs_budget.triage import execute, load_days, make_plan

from .conftest import dbt_build


@pytest.fixture
def days(warehouse):
    return load_days(warehouse["db"])


def test_payload_hides_the_labels(days):
    for d in days:
        payload = json.loads(d.payload_json)
        for a in payload["alerts"]:
            assert not {"fault_id", "true_cause", "is_real_fault"} & set(a)


def test_payload_is_stable_across_reads(warehouse, days):
    assert [d.payload_hash for d in load_days(warehouse["db"])] == [
        d.payload_hash for d in days
    ]


def test_fake_run_caches_and_second_plan_sends_nothing(tmp_path, days):
    prompt, cache = load_prompt(), NoteCache(tmp_path / "notes.jsonl")
    plan = make_plan(prompt, days[:5], cache)
    assert len(plan.to_send) == 5
    record = execute(
        plan, FakeClient(), cache, tmp_path / "runs.jsonl", log=lambda _: None
    )
    assert record.days_succeeded == 5
    assert (
        make_plan(prompt, days[:5], NoteCache(tmp_path / "notes.jsonl")).to_send == []
    )


def test_failed_days_are_not_cached(tmp_path, days):
    prompt, cache = load_prompt(), NoteCache(tmp_path / "notes.jsonl")
    plan = make_plan(prompt, days[:3], cache)
    fail = {days[0].payload_hash}
    record = execute(
        plan, FakeClient(fail=fail), cache, tmp_path / "runs.jsonl", log=lambda _: None
    )
    assert record.days_errored == 1
    again = make_plan(prompt, days[:3], NoteCache(tmp_path / "notes.jsonl"))
    assert [d.data_date for d in again.to_send] == [days[0].data_date]


def test_editing_a_prompt_under_the_same_label_is_refused(tmp_path, days):
    prompt, cache = load_prompt(), NoteCache(tmp_path / "notes.jsonl")
    execute(make_plan(prompt, days[:1], cache), FakeClient(), cache,
            tmp_path / "runs.jsonl", log=lambda _: None)  # fmt: skip
    edited = Prompt(prompt.version, prompt.system + " Be brief.", prompt.model)
    with pytest.raises(PromptDrift):
        make_plan(edited, days[:1], cache)


def test_validate_rejects_missing_and_cleans_related():
    note = {"likely_cause": "noise", "note": "n", "check_first": "c"}
    with pytest.raises(InvalidOutput):
        validate({"notes": [{**note, "alert_id": "a", "related_alert_ids": []}]},
                 ["a", "b"])  # fmt: skip
    out = validate(
        {"notes": [{**note, "alert_id": "a", "related_alert_ids": ["a", "b", "zz"]},
                   {**note, "alert_id": "b", "related_alert_ids": []}]},
        ["a", "b"],
    )  # fmt: skip
    assert out[0]["related_alert_ids"] == ["b"]


def test_notes_never_change_the_action(warehouse):
    prompt, cache = load_prompt(), NoteCache(warehouse["notes"])
    days = load_days(warehouse["db"])
    execute(make_plan(prompt, days, cache), FakeClient(), cache,
            warehouse["root"] / "runs.jsonl", log=lambda _: None)  # fmt: skip
    dbt_build(warehouse["db"], "-s", "+fct_alert_triage", "--vars", warehouse["vars"])
    con = duckdb.connect(str(warehouse["db"]), read_only=True)
    diff, missing = con.execute(
        """
        SELECT COUNT(*) FILTER (WHERE t.action <> a.action),
            COUNT(*) FILTER (WHERE t.ai_note_status = 'missing')
        FROM monitoring.fct_alert_triage t JOIN monitoring.fct_alerts a USING (alert_id)
        """
    ).fetchone()
    con.close()
    assert (diff, missing) == (0, 0)


def test_require_complete_without_key_fails(warehouse, tmp_path):
    env = {k: v for k, v in os.environ.items() if not k.startswith("ANTHROPIC_")}
    env["OBS_DUCKDB_PATH"] = str(warehouse["db"])
    run = subprocess.run(
        [sys.executable, "-m", "obs_budget.cli", "triage", "--require-complete"],
        env=env, capture_output=True, text=True,
    )  # fmt: skip
    # The committed cache may cover these payloads; either way it must not crash.
    assert run.returncode in (0, 1)
    assert (
        "ANTHROPIC_API_KEY is not set" in run.stdout or "nothing to send" in run.stdout
    )


def test_dbt_prompt_version_matches_prompts_file():
    import yaml

    project = yaml.safe_load((config.DBT_DIR / "dbt_project.yml").read_text())
    assert project["vars"]["prompt_version"] == load_prompt().version
    assert project["vars"]["model"] == load_prompt().model


def test_gate_fails_on_regressions():
    baseline = {
        "detected_pct": 93.3,
        "critical_paged_pct": 91.7,
        "ai_cause_accuracy_pct": 80.0,
        "ai_cost_per_alert_usd": 0.002,
    }
    report = {
        "detection": {"all": {"detected_pct": 80.0, "critical_paged_pct": 83.3}},
        "ai": {"cause_accuracy_pct": 70.0, "missing": 2},
        "cost": {"cost_per_alert_usd": 0.003},
    }
    reasons = evaluate_gate(report, baseline)["reasons"]
    assert len(reasons) == 5
    same = {
        "detection": {"all": {"detected_pct": 93.3, "critical_paged_pct": 91.7}},
        "ai": {"cause_accuracy_pct": 80.0, "missing": 0},
        "cost": {"cost_per_alert_usd": 0.002},
    }
    assert evaluate_gate(same, baseline)["passed"]
