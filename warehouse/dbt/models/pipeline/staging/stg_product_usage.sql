SELECT
    usage_date
    , account_id
    , top_feature
    , active_users
    , session_minutes
    , events
    , _loaded_at
FROM {{ source('raw', 'product_usage') }}
