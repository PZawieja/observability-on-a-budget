import html
import json
from datetime import date, timedelta
from pathlib import Path

import duckdb

from . import config

ACTIONS = [
    ("page_oncall", "Page on-call"),
    ("fix_today", "Fix today"),
    ("monitor", "Monitor"),
    ("auto_acknowledge", "Auto-acknowledge"),
]
CAUSE_LABELS = {
    "late_load": "late load",
    "partial_load": "partial load",
    "duplicate_load": "duplicate load",
    "schema_change": "schema change",
    "null_spike": "null spike",
    "unit_change": "unit change",
    "calendar_effect": "calendar effect",
    "noise": "noise",
}
REPO = "https://github.com/PZawieja/observability-on-a-budget"


def esc(value) -> str:
    return html.escape("" if value is None else str(value))


def fmt_num(v) -> str:
    if v is None:
        return "–"
    if abs(v) >= 1000:
        return f"{v:,.0f}"
    if abs(v) >= 10:
        return f"{v:,.1f}"
    return f"{v:.2f}".rstrip("0").rstrip(".") if v != int(v) else f"{int(v)}"


def fetch(con, sql: str) -> list[dict]:
    cur = con.execute(sql)
    names = [d[0] for d in cur.description]
    return [dict(zip(names, r, strict=True)) for r in cur.fetchall()]


def chart_svg(daily: list[dict], faults: list[dict]) -> str:
    days = [config.MONITOR_START + timedelta(n) for n in range(90)]
    counts = {(r["data_date"], r["action"]): r["n"] for r in daily}
    totals = [sum(counts.get((d, a), 0) for a, _ in ACTIONS) for d in days]
    ymax = max(max(totals), 1)
    step = 1 if ymax <= 6 else 2
    ytop = ((ymax + step - 1) // step) * step
    w, h, left, top, bottom = 960, 250, 48, 12, 64
    plot_h = h - top - bottom
    slot = (w - left - 8) / len(days)
    bar = slot - 2
    parts = []
    for y in range(0, ytop + 1, step):
        yy = top + plot_h - plot_h * y / ytop
        parts.append(
            f'<line class="grid" x1="{left}" x2="{w - 8}" y1="{yy:.1f}" y2="{yy:.1f}"/>'
            f'<text class="tick" x="{left - 6}" y="{yy + 4:.1f}" '
            f'text-anchor="end">{y}</text>'
        )
    for i, d in enumerate(days):
        x = left + i * slot + 1
        base = top + plot_h
        for a, label in ACTIONS:
            n = counts.get((d, a), 0)
            if not n:
                continue
            bh = plot_h * n / ytop
            tip = f"{d:%a %d %b}: {n} × {label}"
            parts.append(
                f'<rect class="a-{a}" x="{x:.1f}" y="{base - bh + 1:.1f}" '
                f'width="{bar:.1f}" height="{max(bh - 2, 1):.1f}" rx="2" '
                f'data-tip="{esc(tip)}"/>'
            )
            base -= bh
        if d.day == 1 or i == 0:
            parts.append(
                f'<text class="tick" x="{x:.1f}" y="{top + plot_h + 16}">'
                f"{d:%b %-d}</text>"
            )
    split = (config.TUNING_END - config.MONITOR_START).days + 1
    sx = left + split * slot
    parts.append(
        f'<line class="split" x1="{sx:.1f}" x2="{sx:.1f}" y1="{top}" '
        f'y2="{top + plot_h}"/><text class="tick" x="{sx + 4:.1f}" y="{top + 10}">'
        "held-out days →</text>"
    )
    my = top + plot_h + 36
    parts.append(
        f'<text class="tick" x="{left - 6}" y="{my + 4}" text-anchor="end">'
        "faults</text>"
    )
    for f in faults:
        i = (f["data_date"] - config.MONITOR_START).days
        cx = left + i * slot + slot / 2
        tip = f"{f['data_date']:%a %d %b}: {f['detail']} ({f['table_name']})"
        cls = "fault" if f["is_fault"] else "benign"
        parts.append(
            f'<circle class="{cls}" cx="{cx:.1f}" cy="{my}" r="4.5" '
            f'data-tip="{esc(tip)}"/>'
        )
    return (
        f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="Alerts per day by rule '
        f'action, with planted faults marked below">{"".join(parts)}</svg>'
    )


def legend() -> str:
    items = "".join(
        f'<li><span class="sw a-{a}"></span>{label}</li>' for a, label in ACTIONS
    )
    return (
        f'<ul class="legend">{items}<li><span class="dot fault"></span>planted '
        'fault</li><li><span class="dot benign"></span>calendar effect</li></ul>'
    )


def faults_table(report: dict, ai_by_fault: dict) -> str:
    rows = []
    for f in report["faults"]:
        fired = f["fired"] or []
        if not f["is_fault"]:
            verdict = "benign"
        elif not fired:
            verdict = "missed"
        elif f["pages"]:
            verdict = "paged"
        else:
            verdict = "alerted"
        ai = ai_by_fault.get(f["fault_id"])
        rows.append(
            f'<tr class="v-{verdict}"><td>{f["data_date"]:%b %d}'
            f"{' <small>held out</small>' if f['held_out'] else ''}</td>"
            f"<td>{esc(f['table_name'])}</td>"
            f"<td>{esc(CAUSE_LABELS[f['fault_type']])}"
            f"{' <small>critical</small>' if f['critical'] else ''}"
            f"<br><small>{esc(f['detail'])}</small></td>"
            f'<td><span class="verdict">{verdict}</span></td>'
            f"<td>{len(fired)}</td><td>{f['pages']}</td>"
            f"<td>{esc(ai) if ai else '–'}</td></tr>"
        )
    return (
        "<table><thead><tr><th>Day</th><th>Table</th><th>What was planted</th>"
        "<th>Result</th><th>Alerts</th><th>Pages</th><th>AI said</th></tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table>"
    )


def alert_log(alerts: list[dict]) -> str:
    rows = []
    for a in alerts:
        expected = (
            f"{fmt_num(a['expected_low'])}–{fmt_num(a['expected_high'])}"
            if a["expected_high"] is not None
            else ""
        )
        observed = a["detail"] or fmt_num(a["observed"])
        note = (
            f"<strong>{esc(CAUSE_LABELS.get(a['ai_likely_cause'], ''))}.</strong> "
            f"{esc(a['ai_note'])}<br><small>Check first: "
            f"{esc(a['ai_check_first'])}</small>"
            if a["ai_note"]
            else '<small class="muted">no note</small>'
        )
        rows.append(
            f'<tr data-action="{a["action"]}"><td>{a["data_date"]:%b %d}</td>'
            f"<td>{esc(a['relation_name'])}<br><small>{esc(a['metric_name'])}</small>"
            f"</td><td>{esc(observed)}"
            f"{f'<br><small>expected {expected}</small>' if expected else ''}</td>"
            f'<td><span class="pill a-{a["action"]}">'
            f"{dict(ACTIONS)[a['action']]}</span></td>"
            f"<td>{esc(CAUSE_LABELS[a['true_cause']])}</td><td>{note}</td></tr>"
        )
    buttons = "".join(
        f'<button data-filter="{a}">{label}</button>' for a, label in ACTIONS
    )
    return (
        f'<div class="filters"><button data-filter="all" class="on">All</button>'
        f'{buttons}</div><table class="log"><thead><tr><th>Day</th><th>Alert</th>'
        "<th>Observed</th><th>Rules</th><th>Planted cause</th>"
        "<th>AI note (advisory)</th></tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table>"
    )


def write_report(report: dict, db_path: Path, out_dir: Path = config.REPORT_DIR):
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        daily = fetch(
            con,
            "SELECT data_date, action, COUNT(*) AS n FROM monitoring.fct_alerts "
            "GROUP BY ALL",
        )
        faults = fetch(
            con,
            "SELECT * FROM monitoring.stg_fault_log ORDER BY data_date",
        )
        alerts = fetch(
            con,
            "SELECT * FROM monitoring.fct_alert_triage "
            "ORDER BY data_date DESC, action, alert_id",
        )
        runs = fetch(con, "SELECT * FROM monitoring.fct_triage_runs ORDER BY 1")
    finally:
        con.close()

    rank = {a: i for i, (a, _) in enumerate(ACTIONS)}
    ai_by_fault = {}
    for a in sorted(alerts, key=lambda a: rank[a["action"]]):
        if a["fault_id"] and a["ai_likely_cause"] and a["fault_id"] not in ai_by_fault:
            ai_by_fault[a["fault_id"]] = CAUSE_LABELS[a["ai_likely_cause"]]

    d, t, ai, c, b = (
        report["detection"]["all"],
        report["triage"],
        report["ai"],
        report["cost"],
        report["baselines"],
    )
    held = report["detection"]["held_out"]
    tiles = [
        (f"{d['detected']} of {d['faults']}", "planted faults raised an alert"),
        (f"{d['critical_paged']} of {d['critical']}", "critical faults paged on-call"),
        (f"{t['needs_human']} of {t['alerts']}", "alerts left for a human"),
        (
            f"${c['cost_usd']:.2f}" if c["runs"] else "–",
            "for AI notes on all 90 days" if c["runs"] else "AI notes not run yet",
        ),
    ]
    tiles_html = "".join(
        f'<div class="tile"><strong>{v}</strong><span>{label}</span></div>'
        for v, label in tiles
    )
    cause_rows = "".join(
        f"<tr><td>{esc(CAUSE_LABELS[k])}</td><td>{v['correct']} of {v['n']}</td>"
        f"<td>{v['accuracy_pct']}%</td></tr>"
        for k, v in ai["by_true_cause"].items()
    )
    action_rows = "".join(
        f'<tr><td><span class="pill a-{a}">{label}</span></td>'
        f"<td>{t['by_action'].get(a, 0)}</td></tr>"
        for a, label in ACTIONS
    )
    run_rows = (
        "".join(
            f"<tr><td>{esc(r['run_id'])}</td><td>{esc(r['model'])}</td>"
            f"<td>{r['days_sent']}</td><td>{r['alerts_sent']}</td>"
            f"<td>{r['input_tokens']:,} / {r['output_tokens']:,}</td>"
            f"<td>${r['cost_usd']:.4f}</td></tr>"
            for r in runs
        )
        or '<tr><td colspan="6">No AI run yet.</td></tr>'
    )
    per_month = (c["cost_per_day_usd"] or 0) * 30
    body = TEMPLATE.format(
        tiles=tiles_html,
        chart=chart_svg(daily, faults),
        legend=legend(),
        faults=faults_table(report, ai_by_fault),
        held=f"{held['detected']} of {held['faults']} detected, "
        f"{held['critical_paged']} of {held['critical']} critical paged",
        cleared=t["cleared_pct"],
        action_rows=action_rows,
        cascades=t["cascades"],
        false_pages=t["false_pages"],
        pages=t["by_action"].get("page_oncall", 0),
        dow=b["dow_false_alarms"],
        flat=b["flat_false_alarms"],
        ai_acc=ai["cause_accuracy_pct"] if ai["noted"] else "–",
        ai_noted=ai["noted"],
        ai_alerts=ai["alerts"],
        cause_rows=cause_rows or '<tr><td colspan="3">No notes yet.</td></tr>',
        fp_benign=ai["false_pages_called_benign"],
        fp_total=ai["false_pages"],
        run_rows=run_rows,
        per_alert=f"${c['cost_per_alert_usd']:.4f}" if c["cost_per_alert_usd"] else "–",
        per_month=f"${per_month:.2f}" if c["runs"] else "–",
        log=alert_log(alerts),
        repo=REPO,
        generated=date.today().isoformat(),
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "index.html"
    path.write_text(body)
    (out_dir / "report.json").write_text(json.dumps(report, indent=2, default=str))
    return path


TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Ledgerkite data monitoring, 90 days · observability-on-a-budget</title>
<meta name="description" content="SQL monitors, rules triage and advisory AI notes on a
simulated pipeline with planted faults: what was caught, what paged, what it cost.">
<style>
:root {{
  color-scheme: light;
  --surface: #fcfcfb; --surface-2: #f3f2ef; --line: #e2e1dc;
  --text: #0b0b0b; --text-2: #52514e; --muted: #7a7974;
  --a-page_oncall: #e34948; --a-fix_today: #6250d6;
  --a-monitor: #eda100; --a-auto_acknowledge: #1baf7a;
  --fault: #0b0b0b;
}}
@media (prefers-color-scheme: dark) {{
  :root {{
    color-scheme: dark;
    --surface: #1a1a19; --surface-2: #232322; --line: #383835;
    --text: #f0efec; --text-2: #c3c2b7; --muted: #8d8c85;
    --a-page_oncall: #e66767; --a-fix_today: #9085e9;
    --a-monitor: #c98500; --a-auto_acknowledge: #199e70;
    --fault: #f0efec;
  }}
}}
* {{ box-sizing: border-box; }}
body {{ margin: 0; background: var(--surface); color: var(--text);
  font: 15px/1.55 system-ui, -apple-system, "Segoe UI", sans-serif; }}
main {{ max-width: 1040px; margin: 0 auto; padding: 40px 24px 64px; }}
h1 {{ font-size: 28px; line-height: 1.2; margin: 0 0 8px; }}
h2 {{ font-size: 19px; margin: 48px 0 8px; }}
p {{ color: var(--text-2); max-width: 72ch; }}
a {{ color: inherit; }}
small {{ color: var(--muted); }}
.muted {{ color: var(--muted); }}
.tiles {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  gap: 12px; margin: 28px 0 8px; }}
.tile {{ background: var(--surface-2); border-radius: 10px; padding: 16px; }}
.tile strong {{ display: block; font-size: 26px; }}
.tile span {{ color: var(--text-2); font-size: 14px; }}
.chart {{ position: relative; }}
svg {{ width: 100%; height: auto; display: block; }}
svg .grid {{ stroke: var(--line); stroke-width: 1; }}
svg .split {{ stroke: var(--muted); stroke-dasharray: 3 3; }}
svg .tick {{ fill: var(--muted); font-size: 11px; }}
svg rect, svg circle {{ cursor: default; }}
.a-page_oncall {{ fill: var(--a-page_oncall); background: var(--a-page_oncall); }}
.a-fix_today {{ fill: var(--a-fix_today); background: var(--a-fix_today); }}
.a-monitor {{ fill: var(--a-monitor); background: var(--a-monitor); }}
.a-auto_acknowledge {{ fill: var(--a-auto_acknowledge);
  background: var(--a-auto_acknowledge); }}
circle.fault, .dot.fault {{ fill: var(--fault); background: var(--fault); }}
circle.benign {{ fill: var(--surface); stroke: var(--fault); stroke-width: 1.5; }}
.dot.benign {{ border: 1.5px solid var(--fault); }}
.legend {{ display: flex; flex-wrap: wrap; gap: 16px; list-style: none; padding: 0;
  margin: 8px 0 0; color: var(--text-2); font-size: 13px; }}
.legend li {{ display: flex; align-items: center; gap: 6px; }}
.sw {{ width: 12px; height: 12px; border-radius: 3px; display: inline-block; }}
.dot {{ width: 10px; height: 10px; border-radius: 50%; display: inline-block; }}
#tip {{ position: absolute; pointer-events: none; background: var(--text);
  color: var(--surface); font-size: 12px; padding: 6px 8px; border-radius: 6px;
  opacity: 0; transition: opacity .1s; max-width: 280px; }}
table {{ width: 100%; border-collapse: collapse; font-size: 14px; margin-top: 12px; }}
th, td {{ text-align: left; padding: 8px 10px; border-bottom: 1px solid var(--line);
  vertical-align: top; }}
th {{ color: var(--text-2); font-weight: 600; font-size: 13px; }}
.pill {{ color: #fff; padding: 2px 8px; border-radius: 999px; font-size: 12px;
  white-space: nowrap; }}
.pill.a-monitor {{ color: #0b0b0b; }}
.verdict {{ font-weight: 600; }}
.v-missed .verdict {{ color: var(--a-page_oncall); }}
.v-benign .verdict {{ color: var(--muted); }}
.grid2 {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
  gap: 32px; }}
.filters button {{ border: 1px solid var(--line); background: none; color: inherit;
  border-radius: 999px; padding: 4px 12px; margin: 4px 6px 4px 0; cursor: pointer;
  font: inherit; font-size: 13px; }}
.filters button.on {{ background: var(--text); color: var(--surface); }}
.log td:last-child {{ max-width: 380px; }}
footer {{ margin-top: 56px; color: var(--muted); font-size: 13px; }}
</style>
</head>
<body>
<main>
<h1>Ledgerkite data monitoring, 90 days</h1>
<p>A simulated revenue and usage pipeline with faults planted on purpose, watched by
SQL monitors in dbt. Deterministic rules decide who gets paged; an AI note explains
each alert but never changes the decision. Because every fault is planted, every
number on this page is scored against the truth.
<a href="{repo}">Code and method on GitHub</a>.</p>

<div class="tiles">{tiles}</div>

<h2>Alerts per day</h2>
<p>Each bar is one morning's alerts, coloured by what the rules did with them. Dots
below the axis mark the planted faults. Thresholds were tuned on the days left of the
dashed line only.</p>
<div class="chart">{chart}<div id="tip"></div></div>
{legend}

<h2>Every planted fault</h2>
<p>Held-out days: {held}.</p>
{faults}

<div class="grid2">
<section>
<h2>What the rules did</h2>
<p>{cleared}% of alerts were cleared without a human. {cascades} were downstream
cascades of a failure upstream. {false_pages} of {pages} pages had no real fault
behind them.</p>
<table><tbody>{action_rows}</tbody></table>
</section>
<section>
<h2>Why a weekday baseline</h2>
<p>Same monitors, same threshold, two baselines. False alarms from the z-score
monitors over 90 days:</p>
<table><tbody>
<tr><td>Same weekday, previous 8 weeks</td><td><strong>{dow}</strong></td></tr>
<tr><td>Previous 28 days, any weekday</td><td><strong>{flat}</strong></td></tr>
</tbody></table>
</section>
</div>

<div class="grid2">
<section>
<h2>AI notes: did they name the cause?</h2>
<p>{ai_noted} of {ai_alerts} alerts noted. Cause named correctly: {ai_acc}%. Of the
{fp_total} pages with no real fault behind them, the note called {fp_benign} benign.</p>
<table><thead><tr><th>Planted cause</th><th>Named</th><th></th></tr></thead>
<tbody>{cause_rows}</tbody></table>
</section>
<section>
<h2>What it cost</h2>
<p>DuckDB and dbt run free. GitHub Actions minutes are free on a public repository,
and so is GitHub Pages. The only bill is the AI notes: {per_alert} per alert, about
{per_month} a month at this alert rate.</p>
<table><thead><tr><th>Run</th><th>Model</th><th>Days</th><th>Alerts</th>
<th>Tokens in / out</th><th>Cost</th></tr></thead><tbody>{run_rows}</tbody></table>
</section>
</div>

<h2>Alert log</h2>
{log}

<footer>Generated {generated} by <code>obs report</code> from the committed cache.
Ledgerkite is fictional and every number comes from a seeded simulation.</footer>
</main>
<script>
const tip = document.getElementById("tip");
const box = document.querySelector(".chart");
box.addEventListener("mousemove", e => {{
  const t = e.target.dataset && e.target.dataset.tip;
  if (!t) {{ tip.style.opacity = 0; return; }}
  const r = box.getBoundingClientRect();
  tip.textContent = t;
  tip.style.left = Math.min(e.clientX - r.left + 12, r.width - 290) + "px";
  tip.style.top = (e.clientY - r.top - 36) + "px";
  tip.style.opacity = 1;
}});
box.addEventListener("mouseleave", () => tip.style.opacity = 0);
const buttons = document.querySelectorAll(".filters button");
buttons.forEach(b => b.addEventListener("click", () => {{
  buttons.forEach(x => x.classList.remove("on"));
  b.classList.add("on");
  const f = b.dataset.filter;
  document.querySelectorAll(".log tbody tr").forEach(tr => {{
    tr.hidden = f !== "all" && tr.dataset.action !== f;
  }});
}}));
</script>
</body>
</html>
"""
