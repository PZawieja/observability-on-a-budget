import argparse
import json
import subprocess
import sys

from . import config
from .cache import NoteCache, PromptDrift
from .client import BatchClient, SyncClient, has_credentials
from .evaluate import format_report, score
from .gate import baseline_from, evaluate_gate
from .prompts import PromptError, load_prompt
from .triage import execute, load_days, make_plan


def cmd_generate(args) -> int:
    from .generate import generate

    loads = generate()
    print(f"wrote {loads} file loads to {config.LANDING_DIR.name}/ and fault_log.csv")
    return 0


def cmd_load(args) -> int:
    from .load import load

    counts = load()
    print("loaded " + ", ".join(f"{t}: {n:,} rows" for t, n in counts.items()))
    return 0


def cmd_build(args) -> int:
    cmd = ["dbt", "build", "--profiles-dir", "."] + args.dbt_args
    return subprocess.call(cmd, cwd=config.DBT_DIR)


def _plan(args):
    prompt = load_prompt(args.prompt)
    cache = NoteCache(config.NOTES_PATH)
    plan = make_plan(prompt, load_days(config.DUCKDB_PATH), cache)
    alerts = sum(len(d.alert_ids) for d in plan.days)
    print(
        f"prompt {prompt.version} ({prompt.prompt_hash}) on {prompt.model}: "
        f"{len(plan.days)} alert days ({alerts} alerts), {plan.cached} cached, "
        f"{len(plan.to_send)} to send"
        + (f", estimated ${plan.estimated_usd:.4f}" if plan.to_send else "")
    )
    return plan, cache


def cmd_triage(args) -> int:
    plan, cache = _plan(args)
    if args.plan:
        return 0
    if not plan.to_send:
        print("nothing to send: every alert day is answered from the cache")
        return 0
    if not has_credentials():
        print(
            f"ANTHROPIC_API_KEY is not set, so {len(plan.to_send)} alert days have "
            "no AI notes (rules triage is unaffected)"
        )
        return 1 if args.require_complete else 0
    if plan.estimated_usd > args.max_cost:
        print(f"estimated cost is above --max-cost ${args.max_cost:.2f}; not sending")
        return 2
    import anthropic

    client = SyncClient() if args.sync else BatchClient()
    try:
        record = execute(plan, client, cache, config.RUNS_PATH)
    except anthropic.AuthenticationError as exc:
        print(f"the API rejected the key ({exc.status_code}); nothing was sent")
        return 3
    print(
        f"run {record.run_id}: {record.days_succeeded} days noted, "
        f"{record.days_errored} failed, {record.input_tokens:,} in / "
        f"{record.output_tokens:,} out tokens, ${record.cost_usd:.4f}"
    )
    return 1 if args.require_complete and record.days_errored else 0


def cmd_eval(args) -> int:
    report = score(config.DUCKDB_PATH)
    if args.json:
        print(json.dumps(report, indent=2, default=str))
    else:
        print(format_report(report))
    if args.save_baseline:
        config.BASELINE_PATH.parent.mkdir(parents=True, exist_ok=True)
        baseline = baseline_from(report)
        config.BASELINE_PATH.write_text(json.dumps(baseline, indent=2) + "\n")
        print(f"baseline saved to {config.BASELINE_PATH.name}")
        return 0
    if args.gate:
        baseline = json.loads(config.BASELINE_PATH.read_text())
        result = evaluate_gate(report, baseline)
        if result["passed"]:
            print("gate passed against eval/baseline.json")
            return 0
        print("gate FAILED:\n  " + "\n  ".join(result["reasons"]))
        return 1
    return 0


def cmd_report(args) -> int:
    from .report import write_report

    path = write_report(score(config.DUCKDB_PATH), config.DUCKDB_PATH)
    print(f"report written to {path.relative_to(config.ROOT)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="obs", description="Data monitoring on a budget for the Ledgerkite demo."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("generate", help="write 120 days of landing files and the fault log")
    sub.add_parser("load", help="load landing files into raw tables + load log")
    sub.add_parser("build", help="dbt build (extra args pass through)")

    p = sub.add_parser("triage", help="AI notes for every alert day the cache lacks")
    p.add_argument("--prompt", help="prompt version (default: current)")
    p.add_argument("--plan", action="store_true", help="only show what would be sent")
    p.add_argument("--sync", action="store_true", help="Messages API, not a batch")
    p.add_argument(
        "--require-complete",
        action="store_true",
        help="exit 1 if any alert day is left without notes",
    )
    p.add_argument("--max-cost", type=float, default=config.DEFAULT_MAX_COST_USD)

    p = sub.add_parser("eval", help="score monitors, rules and notes vs planted faults")
    p.add_argument("--gate", action="store_true", help="fail on regression vs baseline")
    p.add_argument("--save-baseline", action="store_true")
    p.add_argument("--json", action="store_true")

    sub.add_parser("report", help="write the static HTML report to report/")

    commands = {
        "generate": cmd_generate,
        "load": cmd_load,
        "build": cmd_build,
        "triage": cmd_triage,
        "eval": cmd_eval,
        "report": cmd_report,
    }
    args, extra = parser.parse_known_args(argv)
    if extra and args.command != "build":
        parser.error(f"unrecognized arguments: {' '.join(extra)}")
    args.dbt_args = extra
    try:
        return commands[args.command](args)
    except (PromptError, PromptDrift) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
