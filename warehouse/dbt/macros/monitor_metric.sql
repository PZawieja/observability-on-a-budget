{#- Rows come from a LEFT JOIN onto the run calendar, so a day with nothing
    visible has one all-NULL row: count a non-null column, and return NULL
    rather than 100% for a null rate on an empty day. -#}
{% macro monitor_metric(metric) -%}
    {%- if metric.kind == 'row_count' -%}
        COUNT(t._loaded_at)
    {%- elif metric.kind == 'count_distinct' -%}
        COUNT(DISTINCT t.{{ metric.column }})
    {%- elif metric.kind == 'sum' -%}
        SUM(t.{{ metric.column }})
    {%- elif metric.kind == 'avg' -%}
        AVG(t.{{ metric.column }})
    {%- elif metric.kind == 'null_rate' -%}
        AVG(CASE WHEN t._loaded_at IS NULL THEN NULL WHEN t.{{ metric.column }} IS NULL THEN 1.0 ELSE 0.0 END)
    {%- elif metric.kind == 'duplicate_rate' -%}
        CASE WHEN COUNT(t._loaded_at) > 0 THEN 1 - COUNT(DISTINCT t.{{ metric.column }}) / COUNT(t._loaded_at) END
    {%- else -%}
        {{ exceptions.raise_compiler_error("unknown metric kind " ~ metric.kind) }}
    {%- endif -%}
{%- endmacro %}

{% macro monitor_type(metric) -%}
    {%- if metric.kind in ('row_count', 'count_distinct') -%}volume
    {%- elif metric.kind == 'null_rate' -%}null_rate
    {%- elif metric.kind == 'duplicate_rate' -%}uniqueness
    {%- else -%}variance{%- endif -%}
{%- endmacro %}
