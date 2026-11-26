-- Parent/child edges of the monitored pipeline, read from dbt's graph at
-- compile time: the same lineage manifest.json holds, without parsing a file.
{%- set edges = [] -%}
{%- if execute -%}
    {%- set names = {} -%}
    {%- for uid, src in graph.sources.items() -%}
        {%- do names.update({uid: src.name}) -%}
    {%- endfor -%}
    {%- for uid, node in graph.nodes.items() if node.resource_type == 'model' -%}
        {%- do names.update({uid: node.name}) -%}
    {%- endfor -%}
    {%- for node in graph.nodes.values() if node.resource_type == 'model' and 'pipeline' in node.fqn -%}
        {%- for parent in node.depends_on.nodes -%}
            {%- do edges.append((node.name, 'model', names[parent])) -%}
        {%- endfor -%}
    {%- endfor -%}
    {%- for exp in graph.exposures.values() -%}
        {%- for parent in exp.depends_on.nodes -%}
            {%- do edges.append(('exposure:' ~ exp.name, 'exposure', names[parent])) -%}
        {%- endfor -%}
    {%- endfor -%}
{%- endif %}
{% if edges %}
    SELECT
        child
        , child_type
        , parent
    FROM (
        VALUES
        {%- for child, child_type, parent in edges %}
            ('{{ child }}', '{{ child_type }}', '{{ parent }}'){{ "," if not loop.last }}
        {%- endfor %}
    ) AS t (child, child_type, parent)
{% else %}
    SELECT
        CAST(NULL AS VARCHAR) AS child
        , CAST(NULL AS VARCHAR) AS child_type
        , CAST(NULL AS VARCHAR) AS parent
    WHERE FALSE
{% endif %}
