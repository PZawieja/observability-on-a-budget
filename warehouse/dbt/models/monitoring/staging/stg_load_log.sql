SELECT
    load_id
    , table_name
    , data_date
    , file_name
    , loaded_at
    , row_count
    , CAST(columns AS VARCHAR []) AS column_names  -- noqa: RF04, LT01
FROM {{ source('raw', 'load_log') }}
