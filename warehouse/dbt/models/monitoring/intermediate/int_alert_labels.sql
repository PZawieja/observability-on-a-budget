-- Ground truth for each alert: the planted fault (or benign calendar effect)
-- on that day in the alert's own table or any table upstream of it. In a real
-- team these labels come from people acknowledging alerts.
SELECT
    a.alert_id
    , f.fault_id
    , COALESCE(f.fault_type, 'noise') AS true_cause
    , COALESCE(f.is_fault, FALSE) AS is_real_fault
    , COALESCE(f.critical, FALSE) AS is_critical_fault
FROM {{ ref('int_alerts') }} AS a
LEFT JOIN {{ ref('stg_fault_log') }} AS f
    ON
        a.data_date = f.data_date
        AND (
            a.relation_name = f.table_name
            OR EXISTS (
                SELECT 1
                FROM {{ ref('int_lineage_closure') }} AS c
                WHERE c.node = a.relation_name AND c.ancestor = f.table_name
            )
        )
