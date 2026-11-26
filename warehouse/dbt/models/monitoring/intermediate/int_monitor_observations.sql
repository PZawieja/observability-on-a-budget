-- One row per monitored model, metric and data day, computed only from rows
-- whose file had landed by that day's run: what the 06:00 run actually saw.
{% for m in var('monitored_models') %}
    {%- set outer_loop = loop -%}
    {%- for metric in m.metrics %}
        SELECT
            '{{ m.name }}' AS relation_name
            , '{{ metric.name }}' AS metric_name
            , '{{ monitor_type(metric) }}' AS monitor
            , CAST({{ metric.get('z_threshold', var('z_threshold')) }} AS DOUBLE) AS z_threshold
            , c.data_date
            , c.run_at
            , c.is_monitored
            , CAST({{ monitor_metric(metric) }} AS DOUBLE) AS observed
        FROM {{ ref('int_run_calendar') }} AS c
        LEFT JOIN {{ ref(m.name) }} AS t
            ON
                c.data_date = t.{{ m.date_column }}
                AND t._loaded_at <= c.run_at
        GROUP BY ALL
        {% if not (outer_loop.last and loop.last) %}UNION ALL{% endif %}
    {%- endfor %}
{% endfor %}
