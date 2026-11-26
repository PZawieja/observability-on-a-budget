-- Rules decide the action; the AI note sits next to it and never changes it.
WITH notes AS (
    SELECT * FROM {{ ref('stg_triage_notes') }}
    WHERE
        prompt_version = '{{ var("prompt_version") }}'
        AND model = '{{ var("model") }}'
    QUALIFY ROW_NUMBER() OVER (PARTITION BY alert_id ORDER BY created_at DESC) = 1
)

SELECT
    a.*
    , n.likely_cause AS ai_likely_cause
    , n.note AS ai_note
    , n.check_first AS ai_check_first
    , n.related_alert_ids AS ai_related_alert_ids
    , n.run_id AS ai_run_id
    , CASE WHEN n.alert_id IS NULL THEN 'missing' ELSE 'noted' END AS ai_note_status
FROM {{ ref('fct_alerts') }} AS a
LEFT JOIN notes AS n ON a.alert_id = n.alert_id
