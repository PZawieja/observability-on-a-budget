import csv
import hashlib

from obs_budget.generate import FAULTS, generate


def read(path):
    with path.open() as f:
        return list(csv.DictReader(f))


def test_generation_is_deterministic(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    generate(a, fault_log=tmp_path / "fa.csv")
    generate(b, fault_log=tmp_path / "fb.csv")
    for rel in [
        "_loads.csv",
        "billing_events/2026-10-27.csv",
        "accounts/2026-10-14.csv",
    ]:
        assert (
            hashlib.sha256((a / rel).read_bytes()).digest()
            == hashlib.sha256((b / rel).read_bytes()).digest()
        )
    assert (tmp_path / "fa.csv").read_text() == (tmp_path / "fb.csv").read_text()


def test_faults_are_planted(warehouse):
    landing = warehouse["landing"]
    loads = read(landing / "_loads.csv")
    dup = [r for r in loads if r["file"] == "billing_events/2026-10-06.csv"]
    assert len(dup) == 2
    late = next(r for r in loads if r["file"] == "billing_events/2026-09-03.csv")
    assert late["loaded_at"].startswith("2026-09-04 09:40")
    with (landing / "accounts/2026-10-14.csv").open() as f:
        header = f.readline().strip().split(",")
    assert "plan_name" in header and "plan" not in header
    partial = len(read(landing / "billing_events/2026-10-27.csv"))
    normal = len(read(landing / "billing_events/2026-10-20.csv"))
    assert partial < normal * 0.5


def test_fault_log_matches_schedule(warehouse):
    log = read(warehouse["root"] / "fault_log.csv")
    assert len(log) == len(FAULTS)
    assert {r["fault_type"] for r in log if r["is_fault"] == "false"} == {
        "calendar_effect"
    }
