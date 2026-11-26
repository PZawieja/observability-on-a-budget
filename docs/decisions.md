# Design decisions

## Rules in SQL, not in the prompt

The triage post put its rules inside the LLM prompt: severity from downstream dependents and false-positive rate, noise from the rate or a near-threshold value, and an action from those. Every one of those rules is deterministic. In a prompt they cost tokens, can be applied inconsistently, and can't be tested. In `fct_alerts` they're one `CASE` expression that runs free on every build and is covered by dbt tests. The LLM gets the rule action as an input and is asked for what rules can't produce: a likely cause, a first check, and links between alerts.

The thresholds are scaled to this project. The post's "more than 10 dependents" assumes a large DAG; here a source has 4 to 7 descendants, so critical means 3 or more. Two rules were added. A schema change that only adds columns is low severity, because nothing downstream reads a column it doesn't know about. And schema changes are never auto-acknowledged, which the post recommended in a warning box but left out of its rules.

## AI notes are advisory

`fct_alert_triage` joins the note next to the rule action and a test checks the action never changes. An LLM that can silence a page is a new way to miss an incident; one that explains a page can only save time. The Nov 19 note shows the useful direction: the rules auto-acknowledged a noisy monitor's alert, and the note said the move was too large to dismiss.

## One call per day, all days in one batch

The post's advice was to send all of a morning's alerts in one prompt, so the model can see that three alerts share one late file. That is also cheaper: the system prompt is paid once per day instead of once per alert. All 52 alert days went in one Message Batch at half price. The batch finished in 94 seconds. A live daily run would send one request a morning and could use the Messages API instead (`--sync`).

## Cache by payload hash

Notes are keyed by `sha256(day payload | prompt hash | model)`. The payload is the canonical JSON of that day's alerts, with values rounded in SQL so a rebuild produces the same bytes. If a monitor or rule changes what a day's alerts look like, only that day is sent again. Editing a prompt version's text in place is refused (`PromptDrift`), as in dbt-llm-enrich, so notes under one label always come from one prompt.

## What the 06:00 run saw

Every raw row carries `_loaded_at` from the load log, and `int_monitor_observations` only counts rows that had landed by the next morning's run. Without this, a backfill would see every late file as on time, and the cascade from a late file (empty staging table, missing revenue) would never appear. Variance and rate monitors return NULL on an empty day rather than zero, so a late file raises one volume alert per table, not a sum, an average and a null rate as well.

## Robust z-scores on a log scale, by weekday

Three choices, each made after a run missed something:

- **Same weekday over 8 weeks.** Usage drops by three quarters at weekends. A flat 28-day baseline flags every weekend; the weekday baseline gave 4 false alarms against 75 for the flat one over the same 90 days.
- **Median and MAD.** One bad day in the baseline (a duplicate load) would inflate a standard deviation for 8 weeks. The median and the median absolute deviation ignore it.
- **`log(1 + x)`.** Partial loads, duplicates and unit changes multiply a value. Billing revenue is heavy-tailed, so on a linear scale a 100x drop in amounts stayed under the threshold and the Sep 22 unit change went unnoticed; on a log scale it scored −9.7.

A floor on the scale (`min_log_scale`, 0.08) stops an unusually quiet 8-week window from turning an 8% move into a page.

## Tuning on 60 days, reporting on 90

`z_threshold` and `min_log_scale` were chosen on the first 60 monitored days only, with a rule fixed before looking at the last 30: catch every fault in the tuning days, then the fewest false pages, then the lowest threshold. That gave z = 5 and a floor of 0.08 (z = 4 gave 3 false pages on the tuning days, z = 5 gave 1). On the held-out days it missed one partial load at z −4.9. The README reports the miss instead of lowering the threshold after the fact; the `assert_critical_faults_paged` test is set to warn for the same reason.

## Uniqueness, not volume, for duplicate loads

A file loaded twice doubles a row count, but billing volume is noisy enough that doubling a quiet day can stay under the threshold. The first version missed the Oct 6 duplicate this way. A duplicate-key rate on `event_id` is exact: any duplicate at all is an alert. This is what most teams do in practice with a `unique` test.

## Labels from the fault log

`historical_false_positive_rate` needs to know which past alerts were real. Here that comes from the planted `fault_log`, using only days before the alert, the way acknowledgements would accumulate. A real team would label alerts when they close them; that column is the one thing to start collecting even without any of this code.

## No daily cron

The master plan had a daily Action publishing a fresh page. On simulated data that adds a recurring cost and a repo secret without showing anything a 90-day backfill doesn't, and the backfill can be replayed for free and checked in CI. Running it daily needs a `schedule:` trigger in `pages.yml`, an `ANTHROPIC_API_KEY` secret, and a generator that writes today's file instead of 120 days.

## Cost

The estimate before sending uses characters / 3 for input plus 300 tokens of overhead per request, and 230 output tokens per alert. The first estimate assumed 140 output tokens per alert and undershot the real run by 26% ($0.145 against $0.197); the notes ran to about 250 tokens per alert, and the constant was raised afterwards. The real cost always comes from the API's usage numbers, at the prices checked on the Claude pricing page on 2026-11-25 (Sonnet 5.5: $2 / $10 per million tokens, half on the Batch API).
