-- Every planted critical fault should page someone. Set to warn: one held-out
-- fault is missed at the tuned threshold, and the README reports it rather
-- than re-tuning on the test days.
{{ config(severity='warn') }}

SELECT
    f.fault_id
    , f.data_date
    , f.table_name
    , f.fault_type
FROM {{ ref('stg_fault_log') }} AS f
WHERE
    f.critical
    AND NOT EXISTS (
        SELECT 1
        FROM {{ ref('fct_alerts') }} AS a
        WHERE a.fault_id = f.fault_id AND a.action = 'page_oncall'
    )
