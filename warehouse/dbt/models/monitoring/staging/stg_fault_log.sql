SELECT
    fault_id
    , data_date
    , table_name
    , fault_type
    , detail
    , is_fault
    , critical
    , held_out
FROM {{ ref('fault_log') }}
