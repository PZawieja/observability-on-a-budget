SELECT
    run_id
    , prompt_version
    , model
    , mode
    , batch_id
    , days_seen
    , days_cached
    , days_sent
    , days_succeeded
    , days_errored
    , alerts_sent
    , input_tokens
    , output_tokens
    , cost_usd
    , ROUND(cost_usd / NULLIF(alerts_sent, 0), 6) AS cost_per_alert_usd
    , DATE_DIFF('second', started_at, finished_at) AS wall_seconds
    , started_at
FROM {{ ref('stg_triage_runs') }}
