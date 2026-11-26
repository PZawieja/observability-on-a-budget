SELECT
    run_id
    , prompt_version
    , prompt_hash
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
    , started_at
    , finished_at
FROM READ_JSON(
    '{{ var("runs_path") }}'
    , format = 'newline_delimited'
    , columns = {
        run_id: 'VARCHAR'
        , prompt_version: 'VARCHAR'
        , prompt_hash: 'VARCHAR'
        , model: 'VARCHAR'
        , mode: 'VARCHAR'
        , batch_id: 'VARCHAR'
        , days_seen: 'INTEGER'
        , days_cached: 'INTEGER'
        , days_sent: 'INTEGER'
        , days_succeeded: 'INTEGER'
        , days_errored: 'INTEGER'
        , alerts_sent: 'INTEGER'
        , input_tokens: 'INTEGER'
        , output_tokens: 'INTEGER'
        , cost_usd: 'DOUBLE'
        , started_at: 'TIMESTAMP'
        , finished_at: 'TIMESTAMP'
    }
)
