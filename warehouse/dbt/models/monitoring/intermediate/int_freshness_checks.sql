SELECT
    c.data_date
    , c.run_at
    , c.is_monitored
    , l.table_name AS relation_name
    , MIN(l.loaded_at) AS first_loaded_at
    , DATE_DIFF('minute', CAST(c.data_date + 1 AS TIMESTAMP), MIN(l.loaded_at))
    / 60.0 AS lag_hours
    , MIN(l.loaded_at) <= c.run_at AS visible_at_run
    , lag_hours > {{ var('freshness_sla_hours') }} AS is_alert
FROM {{ ref('int_run_calendar') }} AS c
INNER JOIN {{ ref('stg_load_log') }} AS l ON c.data_date = l.data_date
GROUP BY c.data_date, c.run_at, c.is_monitored, l.table_name
