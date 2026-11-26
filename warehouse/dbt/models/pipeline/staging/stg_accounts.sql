SELECT
    snapshot_date
    , account_id
    , account_name
    , country
    , plan
    , seats
    , billing_mode
    , signed_up_on
    , _loaded_at
FROM {{ source('raw', 'accounts') }}
