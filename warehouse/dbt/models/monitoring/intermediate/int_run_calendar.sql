-- One monitoring run per data day, at run_hour the next morning.
SELECT
    CAST(d.range AS DATE) AS data_date
    , CAST(d.range AS DATE) + INTERVAL 1 DAY
    + TO_HOURS({{ var('run_hour') }}) AS run_at
    , CAST(d.range AS DATE) >= DATE '{{ var("monitor_start_date") }}' AS is_monitored
FROM RANGE(
    DATE '{{ var("start_date") }}'
    , DATE '{{ var("end_date") }}' + INTERVAL 1 DAY
    , INTERVAL 1 DAY
) AS d
