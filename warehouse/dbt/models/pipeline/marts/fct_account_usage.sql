SELECT
    u.usage_date
    , u.account_id
    , a.plan
    , SUM(u.active_users) AS active_users
    , SUM(u.session_minutes) AS session_minutes
    , SUM(u.events) AS events
    , MAX(u._loaded_at) AS _loaded_at
FROM {{ ref('stg_product_usage') }} AS u
LEFT JOIN {{ ref('dim_accounts') }} AS a ON u.account_id = a.account_id
GROUP BY 1, 2, 3
