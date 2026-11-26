SELECT
    b.event_date AS revenue_date
    , COALESCE(a.plan, 'unknown') AS plan
    , COUNT(*) AS billing_events
    , SUM(b.amount_usd) AS net_revenue_usd
    , MAX(b._loaded_at) AS _loaded_at
FROM {{ ref('stg_billing_events') }} AS b
LEFT JOIN {{ ref('dim_accounts') }} AS a ON b.account_id = a.account_id
GROUP BY 1, 2
