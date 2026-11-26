import duckdb


def q(warehouse, sql):
    con = duckdb.connect(str(warehouse["db"]), read_only=True)
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


def test_every_tuning_fault_detected_and_critical_ones_paged(warehouse):
    missed = q(
        warehouse,
        """
        SELECT f.fault_id FROM monitoring.stg_fault_log f
        WHERE f.is_fault AND NOT f.held_out AND NOT EXISTS (
            SELECT 1 FROM monitoring.fct_alerts a WHERE a.fault_id = f.fault_id)
        """,
    )
    assert missed == []
    unpaged = q(
        warehouse,
        """
        SELECT f.fault_id FROM monitoring.stg_fault_log f
        WHERE f.critical AND NOT f.held_out AND NOT EXISTS (
            SELECT 1 FROM monitoring.fct_alerts a
            WHERE a.fault_id = f.fault_id AND a.action = 'page_oncall')
        """,
    )
    assert unpaged == []


def test_late_file_cascade_points_at_the_source(warehouse):
    rows = q(
        warehouse,
        """
        SELECT relation_name, upstream_failing, action FROM monitoring.fct_alerts
        WHERE data_date = '2026-09-03' ORDER BY relation_name
        """,
    )
    by_rel = {r[0]: r for r in rows}
    assert by_rel["billing_events"][2] == "page_oncall"
    assert by_rel["stg_billing_events"][1] == ["billing_events"]
    assert by_rel["stg_billing_events"][2] == "auto_acknowledge"


def test_rename_alerts_once_and_added_column_is_low(warehouse):
    rows = q(
        warehouse,
        """
        SELECT data_date::VARCHAR, change_kind, action FROM monitoring.fct_alerts
        WHERE monitor = 'schema' ORDER BY data_date
        """,
    )
    assert rows == [
        ("2026-09-15", "added_only", "monitor"),
        ("2026-10-14", "removed_or_renamed", "page_oncall"),
    ]


def test_weekday_baseline_beats_flat_baseline(warehouse):
    dow, flat = q(
        warehouse,
        """
        SELECT COUNT(*) FILTER (WHERE is_alert), COUNT(*) FILTER (WHERE is_alert_flat)
        FROM monitoring.int_monitor_scores
        WHERE is_monitored AND relation_name = 'stg_product_usage'
            AND metric_name = 'row_count'
        """,
    )[0]
    assert dow < flat


def test_noisy_monitor_gets_auto_acknowledged(warehouse):
    actions = q(
        warehouse,
        """
        SELECT action, COUNT(*) FROM monitoring.fct_alerts
        WHERE metric_name = 'session_minutes_avg' AND true_cause = 'noise'
        GROUP BY 1
        """,
    )
    counts = dict(actions)
    assert counts.get("auto_acknowledge", 0) > 0.8 * sum(counts.values())
