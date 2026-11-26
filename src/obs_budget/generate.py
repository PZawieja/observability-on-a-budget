import csv
import math
import random
import shutil
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path

from . import config

SEED = 20261124
N_ACCOUNTS = 600
PLANS = {"Starter": 12, "Growth": 24, "Scale": 45}
PLAN_WEIGHTS = [45, 40, 15]
COUNTRIES = ["US", "DE", "GB", "NL", "FR", "PL", "ES", "CA"]
COUNTRY_WEIGHTS = [40, 14, 10, 9, 9, 8, 6, 4]
FEATURES = [
    "inbox",
    "macros",
    "reports",
    "automations",
    "knowledge_base",
    "live_chat",
    "sla_policies",
    "integrations",
]
INDUSTRIES = ["accounting", "retail", "software", "education", "logistics", "health"]
FIRST = [
    "Alder", "Birch", "Cedar", "Delta", "Ember", "Fjord", "Granite", "Harbor",
    "Iris", "Juniper", "Kestrel", "Linden", "Maple", "North", "Orchard", "Pine",
    "Quarry", "Rowan", "Summit", "Tidal", "Union", "Vale", "Willow", "Yarrow",
    "Aspen", "Bramble", "Copper", "Dune", "Elm", "Falcon", "Garnet", "Heron",
]  # fmt: skip
SECOND = [
    "Print Co", "Labs", "Logistics", "Dental", "Studio", "Foods", "Legal",
    "Analytics", "Supply", "Health", "Travel", "Works", "Bikes", "Energy",
    "Books", "Clinic", "Partners", "Retail", "Robotics", "Media",
]  # fmt: skip

TABLES = {
    "billing_events": [
        "event_id",
        "account_id",
        "event_type",
        "event_at",
        "amount_cents",
    ],
    "product_usage": [
        "usage_date",
        "account_id",
        "top_feature",
        "active_users",
        "session_minutes",
        "events",
    ],
    "accounts": [
        "snapshot_date",
        "account_id",
        "account_name",
        "country",
        "plan",
        "seats",
        "billing_mode",
        "signed_up_on",
    ],
}


@dataclass(frozen=True)
class Fault:
    day: date
    table: str
    fault_type: str
    detail: str
    critical: bool
    is_fault: bool = True
    param: float = 0.0
    column: str = ""
    new_column: str = ""


D = date
# The ground truth the monitors are scored against. Faults before TUNING_END
# were visible while thresholds were tuned; the rest are held out.
FAULTS = [
    Fault(D(2026, 9, 1), "billing_events", "calendar_effect",
          "first-of-month invoicing run", False, is_fault=False),
    Fault(D(2026, 9, 3), "billing_events", "late_load",
          "file landed 09:40, after the 06:00 run", True, param=9.67),
    Fault(D(2026, 9, 7), "product_usage", "calendar_effect",
          "US Labor Day", False, is_fault=False),
    Fault(D(2026, 9, 9), "product_usage", "partial_load",
          "only 40% of rows arrived", True, param=0.40),
    Fault(D(2026, 9, 15), "accounts", "schema_change",
          "vendor added an industry column", False, new_column="industry"),
    Fault(D(2026, 9, 22), "billing_events", "unit_change",
          "amount_cents sent in dollars", True, param=0.01, column="amount_cents"),
    Fault(D(2026, 9, 29), "product_usage", "null_spike",
          "top_feature empty on 35% of rows", False, param=0.35,
          column="top_feature"),
    Fault(D(2026, 10, 1), "billing_events", "calendar_effect",
          "first-of-month invoicing run", False, is_fault=False),
    Fault(D(2026, 10, 3), "product_usage", "calendar_effect",
          "German Unity Day", False, is_fault=False),
    Fault(D(2026, 10, 6), "billing_events", "duplicate_load",
          "the same file loaded twice", True),
    Fault(D(2026, 10, 9), "billing_events", "late_load",
          "file landed 05:20, past the 04:00 SLA but before the run", False,
          param=5.33),
    Fault(D(2026, 10, 14), "accounts", "schema_change",
          "plan renamed to plan_name for one day", True, column="plan",
          new_column="plan_name"),
    Fault(D(2026, 10, 20), "product_usage", "late_load",
          "file missing until the next day", True, param=26.0),
    Fault(D(2026, 10, 27), "billing_events", "partial_load",
          "only 30% of rows arrived", True, param=0.30),
    Fault(D(2026, 11, 1), "billing_events", "calendar_effect",
          "first-of-month invoicing run", False, is_fault=False),
    Fault(D(2026, 11, 4), "product_usage", "duplicate_load",
          "the same file loaded twice", True),
    Fault(D(2026, 11, 10), "billing_events", "null_spike",
          "account_id empty on 20% of rows", True, param=0.20,
          column="account_id"),
    Fault(D(2026, 11, 17), "accounts", "partial_load",
          "snapshot cut off at 50% of accounts", True, param=0.50),
    Fault(D(2026, 11, 19), "product_usage", "unit_change",
          "session_minutes sent in seconds", True, param=60.0,
          column="session_minutes"),
    Fault(D(2026, 11, 23), "billing_events", "late_load",
          "file landed 11:15, after the 06:00 run", True, param=11.25),
]  # fmt: skip

HOLIDAYS = {D(2026, 9, 7): "US", D(2026, 10, 3): "DE"}


def poisson(rng: random.Random, lam: float) -> int:
    limit, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rng.random()
        if p <= limit:
            return k
        k += 1


def days(start: date, end: date):
    for n in range((end - start).days + 1):
        yield start + timedelta(days=n)


def make_accounts(rng: random.Random) -> list[dict]:
    accounts = []
    names = [f"{a} {b}" for a in FIRST for b in SECOND]
    rng.shuffle(names)
    signups = [
        config.START - timedelta(days=rng.randint(30, 1200)) for _ in range(N_ACCOUNTS)
    ]
    signups += [config.START + timedelta(days=rng.randint(0, 118)) for _ in range(30)]
    for i, signed in enumerate(sorted(signups)):
        plan = rng.choices(list(PLANS), weights=PLAN_WEIGHTS)[0]
        accounts.append(
            {
                "account_id": f"A-{3001 + i}",
                "account_name": names[i],
                "country": rng.choices(COUNTRIES, weights=COUNTRY_WEIGHTS)[0],
                "plan": plan,
                "seats": rng.randint(2, 40),
                "billing_mode": "invoice" if rng.random() < 0.25 else "card",
                "signed_up_on": signed,
                "industry": rng.choice(INDUSTRIES),
            }
        )
    return accounts


def billing_rows(rng: random.Random, day: date, accounts: list[dict]) -> list[dict]:
    live = [a for a in accounts if a["signed_up_on"] <= day]
    weekend = day.weekday() >= 5
    next_month = (day.replace(day=28) + timedelta(days=4)).replace(day=1)
    month_end = next_month - timedelta(days=1)
    events: list[tuple[str, dict, int]] = []
    for a in live:
        anchor = min(a["signed_up_on"].day, month_end.day)
        due = day.day == 1 if a["billing_mode"] == "invoice" else day.day == anchor
        if due:
            events.append(("subscription_charge", a, PLANS[a["plan"]] * a["seats"]))
    for _ in range(poisson(rng, 7 if weekend else 22)):
        events.append(("usage_overage", rng.choice(live), rng.randint(5, 80)))
    for _ in range(poisson(rng, 3 if weekend else 9)):
        events.append(("seat_change", rng.choice(live), rng.randint(4, 120)))
    for _ in range(poisson(rng, 2.5)):
        events.append(("refund", rng.choice(live), -rng.randint(5, 150)))
    rows = []
    for n, (kind, a, dollars) in enumerate(events, 1):
        at = datetime.combine(day, time()) + timedelta(seconds=rng.randint(0, 86399))
        rows.append(
            {
                "event_id": f"BE-{day:%Y%m%d}-{n:04d}",
                "account_id": a["account_id"],
                "event_type": kind,
                "event_at": at.isoformat(sep=" "),
                "amount_cents": dollars * 100 + rng.randint(0, 99),
            }
        )
    return rows


def usage_rows(rng: random.Random, day: date, accounts: list[dict]) -> list[dict]:
    weekend = day.weekday() >= 5
    day_mult = math.exp(rng.gauss(0, 0.06))
    rows = []
    for a in accounts:
        if a["signed_up_on"] > day:
            continue
        p = 0.18 if weekend else 0.82
        if HOLIDAYS.get(day) == a["country"]:
            p = 0.2
        if rng.random() >= p:
            continue
        users = rng.randint(1, a["seats"])
        minutes = round(math.exp(rng.gauss(math.log(35), 0.6)) * day_mult, 1)
        rows.append(
            {
                "usage_date": day.isoformat(),
                "account_id": a["account_id"],
                "top_feature": rng.choice(FEATURES),
                "active_users": users,
                "session_minutes": minutes,
                "events": int(minutes * users * rng.uniform(1.5, 3.0)),
            }
        )
    return rows


def account_rows(day: date, accounts: list[dict], with_industry: bool) -> list[dict]:
    rows = []
    for a in accounts:
        if a["signed_up_on"] > day:
            continue
        row = {k: a[k] for k in TABLES["accounts"] if k in a}
        row["snapshot_date"] = day.isoformat()
        row["signed_up_on"] = a["signed_up_on"].isoformat()
        if with_industry:
            row["industry"] = a["industry"]
        rows.append(row)
    return rows


def apply_fault(
    rng: random.Random, fault: Fault, rows: list[dict], columns: list[str]
) -> tuple[list[dict], list[str]]:
    if fault.fault_type == "partial_load":
        keep = sorted(rng.sample(range(len(rows)), int(len(rows) * fault.param)))
        return [rows[i] for i in keep], columns
    if fault.fault_type == "unit_change":
        for r in rows:
            value = r[fault.column] * fault.param
            r[fault.column] = round(value, 2)
        return rows, columns
    if fault.fault_type == "null_spike":
        for r in rows:
            if rng.random() < fault.param:
                r[fault.column] = ""
        return rows, columns
    if fault.fault_type == "schema_change" and fault.column:
        for r in rows:
            r[fault.new_column] = r.pop(fault.column)
        return rows, [fault.new_column if c == fault.column else c for c in columns]
    return rows, columns


def write_csv(path: Path, rows: list[dict], columns: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def loaded_at(rng: random.Random, day: date, fault: Fault | None) -> datetime:
    midnight = datetime.combine(day + timedelta(days=1), time())
    if fault and fault.fault_type == "late_load":
        return midnight + timedelta(hours=fault.param)
    return midnight + timedelta(minutes=60 + rng.randint(0, 150))


def generate(landing: Path = config.LANDING_DIR, fault_log: Path | None = None):
    rng = random.Random(SEED)
    accounts = make_accounts(rng)
    faults = {(f.day, f.table): f for f in FAULTS if f.is_fault}
    industry_from = next(f.day for f in FAULTS if f.new_column == "industry")
    if landing.exists():
        shutil.rmtree(landing)
    loads = []
    for day in days(config.START, config.END):
        produced = {
            "billing_events": billing_rows(rng, day, accounts),
            "product_usage": usage_rows(rng, day, accounts),
            "accounts": account_rows(day, accounts, day >= industry_from),
        }
        for table, rows in produced.items():
            columns = list(TABLES[table])
            if table == "accounts" and day >= industry_from:
                columns.append("industry")
            fault = faults.get((day, table))
            if fault:
                rows, columns = apply_fault(rng, fault, rows, columns)
            rel = f"{table}/{day.isoformat()}.csv"
            write_csv(landing / rel, rows, columns)
            at = loaded_at(rng, day, fault)
            loads.append({"table_name": table, "data_date": day, "file": rel,
                          "loaded_at": at})  # fmt: skip
            if fault and fault.fault_type == "duplicate_load":
                loads.append({"table_name": table, "data_date": day, "file": rel,
                              "loaded_at": at + timedelta(minutes=20)})  # fmt: skip
    write_csv(
        landing / "_loads.csv",
        [{**r, "load_id": n} for n, r in enumerate(loads, 1)],
        ["load_id", "table_name", "data_date", "file", "loaded_at"],
    )
    write_fault_log(fault_log or config.FAULT_LOG_PATH)
    return len(loads)


def write_fault_log(path: Path) -> None:
    rows = [
        {
            "fault_id": f"F{n:02d}",
            "data_date": f.day.isoformat(),
            "table_name": f.table,
            "fault_type": f.fault_type,
            "detail": f.detail,
            "is_fault": str(f.is_fault).lower(),
            "critical": str(f.critical).lower(),
            "held_out": str(f.day > config.TUNING_END).lower(),
        }
        for n, f in enumerate(FAULTS, 1)
    ]
    write_csv(path, rows, list(rows[0]))
