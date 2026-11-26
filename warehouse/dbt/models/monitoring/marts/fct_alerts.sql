-- Each alert with the context the triage post asks for, and the post's rules
-- applied in SQL so the action is deterministic and free.
WITH alerts AS (
    SELECT
        a.*
        , l.fault_id
        , l.true_cause
        , l.is_real_fault
        , l.is_critical_fault
    FROM {{ ref('int_alerts') }} AS a
    INNER JOIN {{ ref('int_alert_labels') }} AS l ON a.alert_id = l.alert_id
)

, deps AS (
    SELECT
        ancestor AS relation_name
        , COUNT(*) AS downstream_dependents
    FROM {{ ref('int_lineage_closure') }}
    GROUP BY ancestor
)

, upstream AS (
    SELECT
        a.alert_id
        , LIST(DISTINCT u.relation_name ORDER BY u.relation_name) AS upstream_failing
    FROM alerts AS a
    INNER JOIN {{ ref('int_lineage_closure') }} AS c ON a.relation_name = c.node
    INNER JOIN alerts AS u ON c.ancestor = u.relation_name AND a.data_date = u.data_date
    GROUP BY a.alert_id
)

, history AS (
    SELECT
        a.alert_id
        , COUNT(h.alert_id) FILTER (WHERE h.data_date >= a.data_date - 7)
            AS recent_same_alert_count
        , COUNT(h.alert_id) FILTER (WHERE NOT h.is_real_fault) AS false_alerts_28d
        , GREATEST(
            7, LEAST(28, a.data_date - DATE '{{ var("monitor_start_date") }}')
        ) AS history_days
    FROM alerts AS a
    LEFT JOIN alerts AS h
        ON
            a.relation_name = h.relation_name
            AND a.metric_name = h.metric_name
            AND h.data_date BETWEEN a.data_date - 28 AND a.data_date - 1
    GROUP BY a.alert_id, a.data_date
)

, enriched AS (
    SELECT
        a.*
        , COALESCE(u.upstream_failing, []) AS upstream_failing
        , COALESCE(d.downstream_dependents, 0) AS downstream_dependents
        , h.recent_same_alert_count
        , ROUND(h.false_alerts_28d / h.history_days, 3) AS historical_false_positive_rate
        , a.data_date > DATE '{{ var("tuning_end_date") }}' AS is_held_out
    FROM alerts AS a
    LEFT JOIN upstream AS u ON a.alert_id = u.alert_id
    LEFT JOIN deps AS d ON a.relation_name = d.relation_name
    INNER JOIN history AS h ON a.alert_id = h.alert_id
)

, rules AS (
    SELECT
        *
        , LEN(upstream_failing) > 0 AND monitor IN ('volume', 'freshness') AS upstream_caused
        , CASE
            -- A new column breaks nothing downstream; renames and removals do.
            WHEN change_kind = 'added_only' THEN 'low'
            WHEN
                downstream_dependents >= {{ var('critical_min_dependents') }}
                AND historical_false_positive_rate < {{ var('critical_max_fp_rate') }}
                THEN 'critical'
            WHEN downstream_dependents >= {{ var('high_min_dependents') }} THEN 'high'
            ELSE 'low'
        END AS severity
        , historical_false_positive_rate > {{ var('noise_min_fp_rate') }}
        OR is_near_threshold AS likely_noise
    FROM enriched
)

SELECT
    *
    , CASE
        WHEN severity = 'critical' AND NOT upstream_caused AND NOT likely_noise
            THEN 'page_oncall'
        -- The post's warning: never auto-acknowledge a schema change.
        WHEN (upstream_caused OR likely_noise) AND monitor <> 'schema'
            THEN 'auto_acknowledge'
        WHEN severity IN ('critical', 'high') THEN 'fix_today'
        ELSE 'monitor'
    END AS action
FROM rules
