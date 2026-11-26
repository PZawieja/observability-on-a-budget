from pathlib import Path

import duckdb

from . import config

SPLITS = {"tuning": "NOT held_out", "held_out": "held_out", "all": "TRUE"}


def rows(con, sql: str) -> list[dict]:
    cur = con.execute(sql)
    names = [d[0] for d in cur.description]
    return [dict(zip(names, r, strict=True)) for r in cur.fetchall()]


def one(con, sql: str):
    return con.execute(sql).fetchone()[0]


def pct(num: float, den: float) -> float | None:
    return round(100 * num / den, 1) if den else None


def detection(con) -> dict:
    out = {}
    for split, where in SPLITS.items():
        faults = rows(
            con,
            f"""
            SELECT f.fault_id, f.critical,
                COUNT(a.alert_id) > 0 AS detected,
                COUNT(a.alert_id) FILTER (WHERE a.action = 'page_oncall') > 0 AS paged
            FROM monitoring.stg_fault_log AS f
            LEFT JOIN monitoring.fct_alerts AS a ON a.fault_id = f.fault_id
            WHERE f.is_fault AND {where}
            GROUP BY ALL
            """,
        )
        critical = [f for f in faults if f["critical"]]
        out[split] = {
            "faults": len(faults),
            "detected": sum(f["detected"] for f in faults),
            "critical": len(critical),
            "critical_paged": sum(f["paged"] for f in critical),
        }
        out[split]["detected_pct"] = pct(out[split]["detected"], len(faults))
        out[split]["critical_paged_pct"] = pct(
            out[split]["critical_paged"], len(critical)
        )
    return out


def faults_table(con) -> list[dict]:
    return rows(
        con,
        """
        SELECT f.fault_id, f.data_date, f.table_name, f.fault_type, f.detail,
            f.is_fault, f.critical, f.held_out,
            COUNT(a.alert_id) AS alerts,
            COUNT(a.alert_id) FILTER (WHERE a.action = 'page_oncall') AS pages,
            LIST(a.relation_name || '.' || a.metric_name || ' → ' || a.action
                ORDER BY a.alert_id) FILTER (WHERE a.alert_id IS NOT NULL) AS fired
        FROM monitoring.stg_fault_log AS f
        LEFT JOIN monitoring.fct_alerts AS a ON a.fault_id = f.fault_id
        GROUP BY ALL
        ORDER BY f.data_date
        """,
    )


def baselines(con) -> dict:
    # False alarms of the z-score monitors under each baseline: alerts on a day
    # with no planted fault or calendar effect in that table or upstream of it.
    labelled = """
        SELECT s.*, EXISTS (
            SELECT 1 FROM monitoring.stg_fault_log AS f
            WHERE f.data_date = s.data_date AND (
                f.table_name = s.relation_name OR EXISTS (
                    SELECT 1 FROM monitoring.int_lineage_closure AS c
                    WHERE c.node = s.relation_name AND c.ancestor = f.table_name)))
        AS has_cause
        FROM monitoring.int_monitor_scores AS s
        WHERE s.is_monitored AND s.monitor IN ('volume', 'variance')
            AND s.metric_name <> 'session_minutes_avg'
    """
    r = rows(
        con,
        f"""
        SELECT
            COUNT(*) FILTER (WHERE is_alert AND NOT has_cause) AS dow_false_alarms,
            COUNT(*) FILTER (WHERE is_alert_flat AND NOT has_cause)
                AS flat_false_alarms
        FROM ({labelled})
        """,
    )[0]
    return r


def triage(con) -> dict:
    by_action = {
        r["action"]: r["n"]
        for r in rows(
            con, "SELECT action, COUNT(*) AS n FROM monitoring.fct_alerts GROUP BY 1"
        )
    }
    total = sum(by_action.values())
    human = by_action.get("page_oncall", 0) + by_action.get("fix_today", 0)
    pages = rows(
        con,
        """
        SELECT true_cause, COUNT(*) AS n FROM monitoring.fct_alerts
        WHERE action = 'page_oncall' GROUP BY 1 ORDER BY 2 DESC
        """,
    )
    auto = rows(
        con,
        """
        SELECT
            COUNT(*) FILTER (WHERE upstream_caused) AS cascades,
            COUNT(*) FILTER (WHERE upstream_caused AND is_real_fault)
                AS cascades_of_real_faults,
            COUNT(*) FILTER (WHERE action = 'auto_acknowledge' AND is_critical_fault
                AND NOT upstream_caused) AS critical_signal_auto_acked
        FROM monitoring.fct_alerts
        """,
    )[0]
    return {
        "alerts": total,
        "by_action": by_action,
        "needs_human": human,
        "cleared_pct": pct(total - human, total),
        "pages_by_cause": {p["true_cause"]: p["n"] for p in pages},
        "false_pages": sum(
            p["n"] for p in pages if p["true_cause"] in ("noise", "calendar_effect")
        ),
        **auto,
    }


def ai_notes(con) -> dict:
    total = one(con, "SELECT COUNT(*) FROM monitoring.fct_alert_triage")
    noted = rows(
        con,
        """
        SELECT true_cause, ai_likely_cause, action, COUNT(*) AS n
        FROM monitoring.fct_alert_triage
        WHERE ai_note_status = 'noted'
        GROUP BY ALL
        """,
    )
    n = sum(r["n"] for r in noted)
    correct = sum(r["n"] for r in noted if r["true_cause"] == r["ai_likely_cause"])
    by_cause: dict[str, dict] = {}
    for r in noted:
        c = by_cause.setdefault(r["true_cause"], {"n": 0, "correct": 0})
        c["n"] += r["n"]
        c["correct"] += r["n"] * (r["true_cause"] == r["ai_likely_cause"])
    false_pages = [
        r
        for r in noted
        if r["action"] == "page_oncall"
        and r["true_cause"] in ("noise", "calendar_effect")
    ]
    confusion = {}
    for r in noted:
        row = confusion.setdefault(r["true_cause"], {})
        row[r["ai_likely_cause"]] = row.get(r["ai_likely_cause"], 0) + r["n"]
    return {
        "alerts": total,
        "noted": n,
        "missing": total - n,
        "cause_accuracy_pct": pct(correct, n),
        "by_true_cause": {
            k: {**v, "accuracy_pct": pct(v["correct"], v["n"])}
            for k, v in sorted(by_cause.items())
        },
        "false_pages": sum(r["n"] for r in false_pages),
        "false_pages_called_benign": sum(
            r["n"]
            for r in false_pages
            if r["ai_likely_cause"] in ("noise", "calendar_effect")
        ),
        "confusion": confusion,
    }


def cost(con) -> dict:
    r = rows(
        con,
        """
        SELECT COUNT(*) AS runs, COALESCE(SUM(cost_usd), 0) AS cost_usd,
            COALESCE(SUM(input_tokens), 0) AS input_tokens,
            COALESCE(SUM(output_tokens), 0) AS output_tokens,
            COALESCE(SUM(alerts_sent), 0) AS alerts_sent,
            COALESCE(SUM(days_succeeded), 0) AS days
        FROM monitoring.fct_triage_runs
        """,
    )[0]
    r["cost_usd"] = round(r["cost_usd"], 4)
    r["cost_per_alert_usd"] = (
        round(r["cost_usd"] / r["alerts_sent"], 6) if r["alerts_sent"] else None
    )
    r["cost_per_day_usd"] = round(r["cost_usd"] / r["days"], 5) if r["days"] else None
    return r


def score(db_path: Path = config.DUCKDB_PATH) -> dict:
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        return {
            "detection": detection(con),
            "faults": faults_table(con),
            "baselines": baselines(con),
            "triage": triage(con),
            "ai": ai_notes(con),
            "cost": cost(con),
        }
    finally:
        con.close()


def format_report(report: dict) -> str:
    d, t, a, c, b = (
        report["detection"],
        report["triage"],
        report["ai"],
        report["cost"],
        report["baselines"],
    )
    lines = [
        "Detection (planted faults with at least one alert / critical faults paged)"
    ]
    for split in ("tuning", "held_out", "all"):
        s = d[split]
        lines.append(
            f"  {split:9} {s['detected']}/{s['faults']} detected, "
            f"{s['critical_paged']}/{s['critical']} critical paged"
        )
    lines += [
        "",
        f"False alarms from z-score monitors: {b['dow_false_alarms']} with the "
        f"same-weekday baseline, {b['flat_false_alarms']} with a flat 28-day one",
        "",
        f"Triage: {t['alerts']} alerts, {t['needs_human']} need a human "
        f"({t['by_action']}), {t['cleared_pct']}% cleared by rules",
        f"  pages by true cause: {t['pages_by_cause']}",
        f"  {t['cascades']} upstream cascades auto-acknowledged "
        f"({t['cascades_of_real_faults']} of real faults)",
        "",
        f"AI notes: {a['noted']}/{a['alerts']} alerts noted, "
        f"cause accuracy {a['cause_accuracy_pct']}%",
    ]
    for cause, v in a["by_true_cause"].items():
        lines.append(f"  {cause:16} {v['correct']}/{v['n']}")
    lines += [
        f"  false pages the AI called benign: {a['false_pages_called_benign']}"
        f"/{a['false_pages']}",
        "",
        f"AI cost: ${c['cost_usd']:.4f} over {c['runs']} run(s), "
        f"{c['input_tokens']:,} in / {c['output_tokens']:,} out tokens, "
        f"${c['cost_per_alert_usd'] or 0:.5f} per alert",
    ]
    return "\n".join(lines)
