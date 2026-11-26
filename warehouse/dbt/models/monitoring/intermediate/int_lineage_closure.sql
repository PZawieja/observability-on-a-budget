WITH RECURSIVE closure AS (
    SELECT
        child AS node
        , child_type AS node_type
        , parent AS ancestor
    FROM {{ ref('int_lineage_edges') }}
    UNION
    SELECT
        c.node
        , c.node_type
        , e.parent AS ancestor
    FROM closure AS c
    INNER JOIN {{ ref('int_lineage_edges') }} AS e ON c.ancestor = e.child
)

SELECT DISTINCT
    node
    , node_type
    , ancestor
FROM closure
