SELECT
    event_id
    , account_id
    , event_type
    , event_at
    , CAST(event_at AS DATE) AS event_date
    , ROUND(amount_cents / 100.0, 2) AS amount_usd
    , _loaded_at
FROM {{ source('raw', 'billing_events') }}
