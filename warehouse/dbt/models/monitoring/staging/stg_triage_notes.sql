-- read_json with an explicit column list so a fresh clone with an empty cache
-- still builds.
SELECT
    cache_key
    , run_id
    , data_date
    , prompt_version
    , prompt_hash
    , model
    , alert_id
    , likely_cause
    , note
    , check_first
    , related_alert_ids
    , created_at
FROM READ_JSON(
    '{{ var("notes_path") }}'
    , format = 'newline_delimited'
    , columns = {
        cache_key: 'VARCHAR'
        , run_id: 'VARCHAR'
        , data_date: 'DATE'
        , prompt_version: 'VARCHAR'
        , prompt_hash: 'VARCHAR'
        , model: 'VARCHAR'
        , alert_id: 'VARCHAR'
        , likely_cause: 'VARCHAR'
        , note: 'VARCHAR'
        , check_first: 'VARCHAR'
        , related_alert_ids: 'VARCHAR[]'
        , created_at: 'TIMESTAMP'
    }
)
