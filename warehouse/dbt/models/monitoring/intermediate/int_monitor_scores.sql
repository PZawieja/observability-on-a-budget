-- Robust z-scores (median and MAD of log(1 + x)) against two baselines: the
-- same weekday over the previous 8 weeks, which the monitors use, and the
-- previous 28 days regardless of weekday, kept only to count the false alarms
-- it would add. Null and duplicate rates use absolute thresholds instead.
WITH obs AS (
    SELECT
        *
        , SIGN(observed) * LN(1 + ABS(observed)) AS observed_log
    FROM {{ ref('int_monitor_observations') }}
)

, dow AS (
    SELECT
        o.relation_name
        , o.metric_name
        , o.data_date
        , MEDIAN(h.observed) AS dow_median
        , MEDIAN(h.observed_log) AS dow_median_log
        , MAD(h.observed_log) AS dow_mad_log
        , COUNT(h.observed) AS dow_n
    FROM obs AS o
    INNER JOIN obs AS h
        ON
            o.relation_name = h.relation_name
            AND o.metric_name = h.metric_name
            AND h.data_date BETWEEN o.data_date - 56 AND o.data_date - 7
            AND DAYOFWEEK(h.data_date) = DAYOFWEEK(o.data_date)
    GROUP BY 1, 2, 3
)

, flat AS (
    SELECT
        o.relation_name
        , o.metric_name
        , o.data_date
        , MEDIAN(h.observed) AS flat_median
        , MEDIAN(h.observed_log) AS flat_median_log
        , MAD(h.observed_log) AS flat_mad_log
        , COUNT(h.observed) AS flat_n
    FROM obs AS o
    INNER JOIN obs AS h
        ON
            o.relation_name = h.relation_name
            AND o.metric_name = h.metric_name
            AND h.data_date BETWEEN o.data_date - 28 AND o.data_date - 1
    GROUP BY 1, 2, 3
)

, scored AS (
    SELECT
        o.*
        , d.dow_median
        , d.dow_median_log
        , d.dow_n
        , f.flat_median
        , f.flat_n
        , GREATEST(1.4826 * d.dow_mad_log, {{ var('min_log_scale') }}) AS dow_scale
        , (o.observed_log - d.dow_median_log)
        / GREATEST(1.4826 * d.dow_mad_log, {{ var('min_log_scale') }}) AS z_dow
        , (o.observed_log - f.flat_median_log)
        / GREATEST(1.4826 * f.flat_mad_log, {{ var('min_log_scale') }}) AS z_flat
    FROM obs AS o
    LEFT JOIN dow AS d
        ON
            o.relation_name = d.relation_name
            AND o.metric_name = d.metric_name
            AND o.data_date = d.data_date
    LEFT JOIN flat AS f
        ON
            o.relation_name = f.relation_name
            AND o.metric_name = f.metric_name
            AND o.data_date = f.data_date
)

SELECT
    *
    , CASE
        WHEN monitor = 'null_rate'
            THEN observed - dow_median > {{ var('null_rate_jump') }}
        WHEN monitor = 'uniqueness' THEN observed > {{ var('max_duplicate_rate') }}
        ELSE ABS(z_dow) >= z_threshold AND dow_n >= {{ var('dow_min_history') }}
    END
    AND observed IS NOT NULL AS is_alert
    , CASE
        WHEN monitor = 'null_rate'
            THEN observed - flat_median > {{ var('null_rate_jump') }}
        WHEN monitor = 'uniqueness' THEN observed > {{ var('max_duplicate_rate') }}
        ELSE ABS(z_flat) >= z_threshold AND flat_n >= {{ var('flat_min_history') }}
    END
    AND observed IS NOT NULL AS is_alert_flat
FROM scored
