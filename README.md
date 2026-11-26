# observability-on-a-budget

**Watches a data pipeline for the usual breakages (late files, missing rows, duplicates, renamed columns, numbers in the wrong unit), decides which alerts deserve a human, and adds a short AI explanation to each one. 90 days of monitoring cost $0.20.**

<img src="docs/images/report.png" width="820" alt="Report page for 90 days of monitoring a simulated Ledgerkite pipeline. Four tiles: 14 of 15 planted faults raised an alert, 11 of 12 critical faults paged on-call, 31 of 81 alerts left for a human, $0.20 for AI notes on all 90 days. Below, a bar chart of alerts per day coloured by rule action (page on-call, fix today, monitor, auto-acknowledge), with planted faults and calendar effects marked as dots under the axis and a dashed line where the held-out days begin.">

[See the live report →](https://pzawieja.github.io/observability-on-a-budget/)

## At a glance

### The problem

Data breaks quietly. A file arrives after the morning refresh, half the rows go missing, a vendor renames a column, or revenue suddenly reads 100 times too low because cents became dollars. Nobody notices until a dashboard looks wrong in a meeting. Monitoring tools catch these, but they tend to flood a team with alerts, and most of them turn out to be nothing. People start ignoring the channel, and then the one alert that mattered gets ignored too.

### How it works, simply

1. **Check every table every morning.** Did today's file arrive on time? Are there about as many rows as usual for this weekday? Did any column disappear? Are the totals in a normal range? Are there empty or duplicated IDs?
2. **Let plain rules sort the alerts.** If an upstream file is late, everything built from it looks empty too, so only the late file pages someone. Alerts that fire falsely most days get acknowledged automatically. Anything that feeds several dashboards pages on-call.
3. **Add an AI note to each alert.** Claude reads the morning's alerts together and writes, for each one, what probably happened and what to check first. The note is advice. It never changes who gets paged.
4. **Score all of it.** The demo pipeline has 15 faults planted on purpose, plus 5 normal calendar effects such as month-start invoicing, so every number below is measured against the truth.

### What you get

- **Almost every fault caught.** 14 of the 15 planted faults raised an alert, and 11 of the 12 critical ones paged on-call. The one miss is reported, not tuned away (see [What the run showed](#what-the-run-showed)).
- **Fewer alerts for a human.** Of 81 alerts in 90 days, the rules cleared 50 without anyone looking (61.7%). That is in the 60–70% range the [triage post](https://goldlayer.dev/writing/ai-triage-data-monitoring-alerts.html) claimed.
- **Far fewer false alarms from one choice.** Comparing each day with the same weekday in previous weeks gave 4 false alarms. Comparing with the last 28 days gave 75.
- **AI notes that catch what rules can't.** The notes named the right cause for 90.1% of alerts. All 7 pages with no real fault behind them, such as the month-start invoicing spike, were called benign in the note.
- **Pocket-change running cost.** The AI notes for all 90 days cost $0.197, about $0.0024 per alert. Everything else runs free: DuckDB, dbt, GitHub Actions on a public repo, and GitHub Pages.

### Analytics engineering tasks it covers

- Data observability: freshness, volume, schema change, null-rate and uniqueness checks
- Anomaly detection with seasonal baselines in SQL
- Alert triage and on-call routing rules
- Using dbt lineage (sources, models, exposures) to measure blast radius
- Monitoring load history (the equivalent of Snowflake's COPY_HISTORY)
- Adding AI to an operational workflow without letting it make the decision
- Measuring a monitoring setup against known incidents

### Can I use it at work?

- **The rules and the triage pattern work anywhere.** The monitors are plain SQL in dbt models, and the AI step reads one table and writes one JSON file. Most of the SQL ports to Snowflake, BigQuery or Databricks with small dialect changes (`MEDIAN`, `MAD`, list functions).
- **To adapt it:**
  1. List the models you care about under `monitored_models` in [dbt_project.yml](warehouse/dbt/dbt_project.yml), with their date column and the metrics to watch.
  2. Point `stg_load_log` at your warehouse's load history so freshness and schema checks see real arrival times.
  3. Replace the planted-fault labels with your team's alert acknowledgements, which is where a real false-positive rate comes from.
  4. Rewrite the "what the team knows" part of [the prompt](prompts/triage_notes.yml) for your pipeline.

  Expect a few days for a first version. If you already run [Elementary](https://github.com/elementary-data/elementary), keep it for the monitors and borrow only the rules and the notes.
- **Smallest step, this week:** for each alert that fired last month, write down whether it was real. That one column gives you a false-positive rate per monitor, and it's what the rules here depend on.

### Try it in two minutes, no API key

```bash
git clone https://github.com/PZawieja/observability-on-a-budget && cd observability-on-a-budget && uv sync
uv run obs generate && uv run obs load && uv run obs build
uv run obs triage --require-complete && uv run obs eval && uv run obs report
```

The committed AI notes cover every alert, so nothing is sent and nothing is paid. Open `report/index.html` to see the page.

## What it does

It's the working companion to the post [40 data alerts at 6am. AI triaged them in 90 seconds.](https://goldlayer.dev/writing/ai-triage-data-monitoring-alerts.html) That post enriched each alert with lineage and history, then asked an LLM to apply triage rules. The rules in it are deterministic, so here they run in SQL, where they're free, repeatable and testable. The LLM does only what SQL can't: it explains the likely cause, says what to check first, and links alerts that share a cause even when lineage doesn't connect them.

The demo is Ledgerkite, the fictional help-desk SaaS from [dbt-llm-enrich](https://github.com/PZawieja/dbt-llm-enrich), seen this time through its billing and product-usage pipeline. A seeded generator writes 120 days of daily files. The first 30 days are warm-up for the baselines, and the remaining 90 are monitored.

## How it works

```mermaid
flowchart LR
    G[seeded generator<br/>+ fault_log] --> L[obs load<br/>raw tables + load_log]
    L --> P[pipeline models<br/>stg_ → fct_ + exposures]
    P --> O[int_monitor_observations<br/>rows visible at 06:00]
    L --> F[freshness + schema checks]
    O --> S[robust z-scores<br/>same weekday, 8 weeks]
    S --> A[fct_alerts<br/>lineage, history, rules]
    F --> A
    A --> T[obs triage<br/>one Sonnet call per day]
    T --> N[(triage/notes.jsonl<br/>cache)]
    N --> R[fct_alert_triage]
    A --> R
    R --> E[obs eval + gate]
    R --> H[obs report<br/>GitHub Pages]
```

1. **What the 06:00 run saw.** Every row carries the time its file landed. Observations for a day use only rows that had landed by the next morning's run, so a late file looks empty to the monitors, the way it does in real life.
2. **Monitors** (20 per day). For each model in `monitored_models`, these cover row counts, sums and averages, null rates and duplicate-key rates. Load lag against a 04:00 SLA and column changes come from the load log. Volume and value metrics are scored as robust z-scores (median and MAD) of `log(1 + x)` against the same weekday over the previous 8 weeks. Partial loads, duplicates and unit changes all multiply a number, so the log scale makes them stand out.
3. **Context for each alert**, as the post recommends. It lists which upstream tables also failed that morning and how many models and dashboards sit downstream; both come from dbt's graph, the same lineage `manifest.json` holds. It also gives how often this monitor fired in the last week and how often it fired falsely over the last 28 days.
4. **Rules** (`fct_alerts`). These are the post's rules, scaled to a small project. A volume or freshness alert with a failing upstream is a cascade and gets auto-acknowledged. A monitor that fired falsely on more than 30% of recent days, or that barely crossed its threshold, is likely noise. An alert with 3 or more dependents and a clean history is critical and pages on-call. Two additions: an added column is low severity, and, following the post's warning, a schema change is never auto-acknowledged.
5. **AI notes** (`obs triage`). All of a day's alerts go into one request to Claude Sonnet 5.5, and all 52 days go in one Message Batch. Structured outputs force a valid cause from a fixed list. Notes are cached by a hash of the day's alerts, the prompt and the model, so a rebuild sends nothing.

## What the run showed

One live batch on 2026-11-26: 52 alert days, 81 alerts, 94,624 input and 20,481 output tokens, **$0.197**. The batch took 94 seconds.

**Detection.** Thresholds were tuned on the first 60 monitored days only, by a rule fixed beforehand: catch every fault in those days, then the fewest false pages, then the lowest threshold.

| | Planted faults alerted | Critical faults paged |
|---|---:|---:|
| Tuning days (Aug 27 – Oct 25) | 9 of 9 | 6 of 6 |
| Held-out days (Oct 26 – Nov 24) | 5 of 6 | 5 of 6 |

The miss is the Oct 27 partial billing load: 30% of rows arrived, which scored z −4.9 against a threshold of 5. Billing volume swings a lot day to day, so a 70% drop on a quiet Tuesday sits inside the noise. A threshold of 4 would have caught it, and would have added more false pages on the tuning days. The fix isn't a lower threshold. It's a control total: compare the row count against the count the billing system says it sent.

**Triage.**

| Rule action | Alerts |
|---|---:|
| Page on-call | 24 |
| Fix today | 7 |
| Monitor | 1 |
| Auto-acknowledge | 49 |

Of the 24 pages, 17 were real faults. The other 7 were month-start invoicing spikes (6) and one noisy day (1). No rule can know that the 1st is invoicing day unless someone writes it down, which is the post's "triage doesn't replace domain knowledge".

**AI notes.** The cause was named correctly for 73 of 81 alerts (90.1%).

| Planted cause | Named correctly |
|---|---:|
| Late load | 8 of 8 |
| Partial load | 4 of 4 |
| Duplicate load | 4 of 5 |
| Unit change | 5 of 5 |
| Schema change | 3 of 3 |
| Null spike | 2 of 2 |
| Calendar effect | 11 of 11 |
| Noise | 36 of 43 |

All 7 false pages were called benign in the note. On Nov 19 the noisy monitor's alert was auto-acknowledged by the rules, and its note pushed back: the average was about 62 times its baseline, so the monitor's 46% false-positive history was no reason to dismiss it that day. Of the 8 misses, 4 were weekend noise that the note called a weekend effect, 3 were days of unusually large charges that it read as a possible unit change while saying the evidence was thin, and 1 was a small shift in an average on a duplicate-load day that it called noise.

## Quickstart

```bash
uv sync
uv run obs generate      # 120 days of landing files + warehouse/dbt/seeds/fault_log.csv
uv run obs load          # raw tables + raw.load_log in warehouse/dbt/ledgerkite.duckdb
uv run obs build         # dbt build: pipeline, monitors, rules, committed notes
uv run obs triage --plan # what an AI run would send and cost
uv run obs eval          # detection, triage, AI accuracy, cost
uv run obs report        # report/index.html
```

To write fresh notes, export `ANTHROPIC_API_KEY` and run `uv run obs triage` (or `./scripts/live_demo.sh` for the whole sequence). It refuses to send if the estimate is above `--max-cost` (default $1). If you edit the prompt, give it a new version label in [prompts/triage_notes.yml](prompts/triage_notes.yml) and in `dbt_project.yml`. Editing a version in place is refused, so old and new notes stay comparable.

CI rebuilds everything from the seed with no key, replays the notes from the cache, and fails if detection, critical paging, AI accuracy or cost per alert regress against [eval/baseline.json](eval/baseline.json). On every push to main it also publishes the report to GitHub Pages.

## Limits

- **Simulated data.** The faults are planted by the same author who wrote the monitors. The held-out split guards against tuning to the test days, not against knowing which kinds of fault exist.
- **False-positive labels come from the fault log.** A real team would get them from acknowledgements, and they would be noisier.
- **Daily batch, not streaming.** One run a morning, as in most warehouses. There's no daily cron here: it's a backfill. To run it daily, add a `schedule:` trigger and an `ANTHROPIC_API_KEY` secret, at roughly $0.11 a month at this alert rate.
- **DuckDB SQL.** `MEDIAN`, `MAD`, `LIST` and `RANGE` need dialect changes elsewhere.

## Prior art

- [Elementary](https://github.com/elementary-data/elementary) is the closest open-source match: dbt-native anomaly tests for volume, freshness, schema changes and columns, including day-of-week seasonality, plus a report UI. If you want monitors in dbt, start there.
- [dbt source freshness](https://docs.getdbt.com/docs/deploy/source-freshness) covers load lag for sources.
- [Soda Core](https://github.com/sodadata/soda-core) and [Great Expectations](https://github.com/great-expectations/great_expectations) express checks as configuration or code outside dbt.
- Commercial data observability platforms add machine-learned baselines, lineage across tools and incident workflows.

This repo takes a narrower position. The triage is rules you can read in SQL, and the AI is advisory, cached and scored. Every number comes from a run you can replay for free.

## Series

| # | Repo | What it adds |
|---|---|---|
| 1 | [dbt-agentic-engine](https://github.com/PZawieja/dbt-agentic-engine) | Agentic tool use + structured trace |
| 2 | [llmops-eval-harness](https://github.com/PZawieja/llmops-eval-harness) | Scored eval loop, cost/latency tracking, regression gate |
| 3 | [semantic-layer-agent](https://github.com/PZawieja/semantic-layer-agent) | Agent on the dbt Semantic Layer: disambiguation, templates, memory |
| 4 | [governed-analytics-mcp](https://github.com/PZawieja/governed-analytics-mcp) | MCP server that queries as the asker: warehouse RLS, persona evals, audit log |
| 5 | [dbt-llm-enrich](https://github.com/PZawieja/dbt-llm-enrich) | LLM classification as a tested dbt layer: content-hash cache, Batches API, golden-set accuracy tests, cost table |
| 6 | observability-on-a-budget (this repo) | SQL monitors in dbt, rules triage, advisory AI notes, all scored against planted faults |

## Development

```bash
uv sync
uv run pytest -q          # generator, monitors, triage cache, gate (builds a warehouse once)
uvx ruff check . && uvx ruff format --check .
uv run sqlfluff lint warehouse/dbt/models warehouse/dbt/tests
```

Design notes are in [docs/decisions.md](docs/decisions.md). MIT licensed.
