-- A column is new when no file in the previous 7 days had it, and gone when
-- every file in the previous 7 days had it. A one-day rename then alerts once,
-- not again on the day it is reverted.
WITH files AS (
    SELECT
        table_name
        , data_date
        , ANY_VALUE(column_names) AS column_names
    FROM {{ ref('stg_load_log') }}
    GROUP BY 1, 2
)

, cols AS (
    SELECT
        table_name
        , data_date
        , UNNEST(column_names) AS column_name
    FROM files
)

, added AS (
    SELECT
        t.table_name
        , t.data_date
        , LIST(t.column_name ORDER BY t.column_name) AS added_columns
    FROM cols AS t
    WHERE
        NOT EXISTS (
            SELECT 1
            FROM cols AS p
            WHERE
                p.table_name = t.table_name
                AND p.column_name = t.column_name
                AND p.data_date BETWEEN t.data_date - 7 AND t.data_date - 1
        )
    GROUP BY 1, 2
)

, removed AS (
    SELECT
        f.table_name
        , f.data_date
        , p.column_name
    FROM files AS f
    INNER JOIN cols AS p
        ON
            f.table_name = p.table_name
            AND p.data_date BETWEEN f.data_date - 7 AND f.data_date - 1
    WHERE NOT LIST_CONTAINS(f.column_names, p.column_name)
    GROUP BY 1, 2, 3
    HAVING COUNT(DISTINCT p.data_date) = 7
)

, removed_lists AS (
    SELECT
        table_name
        , data_date
        , LIST(column_name ORDER BY column_name) AS removed_columns
    FROM removed
    GROUP BY 1, 2
)

SELECT
    c.data_date
    , c.run_at
    , c.is_monitored
    , f.table_name AS relation_name
    , COALESCE(a.added_columns, []) AS added_columns
    , COALESCE(r.removed_columns, []) AS removed_columns
    , LEN(COALESCE(a.added_columns, [])) + LEN(COALESCE(r.removed_columns, [])) > 0
    AND c.data_date - 7 >= DATE '{{ var("start_date") }}' AS is_alert
FROM {{ ref('int_run_calendar') }} AS c
INNER JOIN files AS f ON c.data_date = f.data_date
LEFT JOIN added AS a ON f.table_name = a.table_name AND f.data_date = a.data_date
LEFT JOIN removed_lists AS r ON f.table_name = r.table_name AND f.data_date = r.data_date
