-- Latest snapshot each account appeared in, so a partial snapshot doesn't drop
-- accounts and a one-day rename doesn't blank the plan.
SELECT
    account_id
    , account_name
    , country
    , plan
    , seats
    , billing_mode
    , signed_up_on
FROM {{ ref('stg_accounts') }}
WHERE plan IS NOT NULL
QUALIFY ROW_NUMBER() OVER (PARTITION BY account_id ORDER BY snapshot_date DESC) = 1
