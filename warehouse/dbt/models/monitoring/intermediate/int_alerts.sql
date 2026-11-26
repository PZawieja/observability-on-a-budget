-- Every monitor that fired on a monitored day, in one shape.
WITH scores AS (
    SELECT * FROM {{ ref('int_monitor_scores') }}
    WHERE is_alert AND is_monitored
)

SELECT
    STRFTIME(data_date, '%Y%m%d') || '-' || relation_name || '-' || metric_name
        AS alert_id
    , data_date
    , run_at
    , relation_name
    , monitor
    , metric_name
    , ROUND(observed, 4) AS observed
    , ROUND(CASE
        WHEN monitor IN ('null_rate', 'uniqueness') THEN 0
        ELSE EXP(dow_median_log - z_threshold * dow_scale) - 1
    END, 4) AS expected_low
    , ROUND(CASE
        WHEN monitor = 'null_rate' THEN dow_median + {{ var('null_rate_jump') }}
        WHEN monitor = 'uniqueness' THEN {{ var('max_duplicate_rate') }}
        ELSE EXP(dow_median_log + z_threshold * dow_scale) - 1
    END, 4) AS expected_high
    , ROUND(dow_median, 4) AS baseline_median
    , CASE WHEN monitor IN ('volume', 'variance') THEN ROUND(z_dow, 2) END AS z_score
    , CASE
        WHEN monitor = 'null_rate'
            THEN
                observed - dow_median
                < {{ var('null_rate_jump') }} * {{ var('near_threshold_margin') }}
        WHEN monitor = 'uniqueness' THEN FALSE
        ELSE ABS(z_dow) < z_threshold * {{ var('near_threshold_margin') }}
    END AS is_near_threshold
    , CAST(NULL AS VARCHAR) AS change_kind
    , CAST(NULL AS VARCHAR) AS detail
FROM scores

UNION ALL

SELECT
    STRFTIME(data_date, '%Y%m%d') || '-' || relation_name || '-loaded_at_lag_hours'
        AS alert_id
    , data_date
    , run_at
    , relation_name
    , 'freshness' AS monitor
    , 'loaded_at_lag_hours' AS metric_name
    , ROUND(lag_hours, 2) AS observed
    , NULL AS expected_low
    , {{ var('freshness_sla_hours') }} AS expected_high
    , NULL AS baseline_median
    , NULL AS z_score
    , lag_hours
    < {{ var('freshness_sla_hours') }} * {{ var('near_threshold_margin') }}
        AS is_near_threshold
    , NULL AS change_kind
    , 'landed ' || STRFTIME(first_loaded_at, '%Y-%m-%d %H:%M')
    || CASE
        WHEN visible_at_run THEN ', before the run'
        ELSE ', after the run, so the run saw no rows'
    END AS detail
FROM {{ ref('int_freshness_checks') }}
WHERE is_alert AND is_monitored

UNION ALL

SELECT
    STRFTIME(data_date, '%Y%m%d') || '-' || relation_name || '-columns' AS alert_id
    , data_date
    , run_at
    , relation_name
    , 'schema' AS monitor
    , 'columns' AS metric_name
    , NULL AS observed
    , NULL AS expected_low
    , NULL AS expected_high
    , NULL AS baseline_median
    , NULL AS z_score
    , FALSE AS is_near_threshold
    , CASE
        WHEN LEN(removed_columns) = 0 THEN 'added_only' ELSE 'removed_or_renamed'
    END AS change_kind
    , CONCAT_WS(
        '; '
        , CASE
            WHEN LEN(added_columns) > 0
                THEN 'added: ' || ARRAY_TO_STRING(added_columns, ', ')
        END
        , CASE
            WHEN LEN(removed_columns) > 0
                THEN 'removed: ' || ARRAY_TO_STRING(removed_columns, ', ')
        END
    ) AS detail
FROM {{ ref('int_schema_checks') }}
WHERE is_alert AND is_monitored
