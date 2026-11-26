# Adapted from harness/gate.py in github.com/PZawieja/llmops-eval-harness by way
# of dbt-llm-enrich: compare a run's aggregate with a saved baseline and fail on
# regressions.
MAX_DETECTION_DROP_PCT = 5.0
MAX_AI_ACCURACY_DROP_PCT = 5.0
MAX_COST_INCREASE_PCT = 25.0


def baseline_from(report: dict) -> dict:
    d = report["detection"]["all"]
    return {
        "detected_pct": d["detected_pct"],
        "critical_paged_pct": d["critical_paged_pct"],
        "ai_cause_accuracy_pct": report["ai"]["cause_accuracy_pct"],
        "ai_cost_per_alert_usd": report["cost"]["cost_per_alert_usd"],
    }


def evaluate_gate(report: dict, baseline: dict) -> dict:
    reasons = []
    now = baseline_from(report)

    if (now["critical_paged_pct"] or 0) < baseline["critical_paged_pct"]:
        reasons.append(
            f"critical faults paged fell from {baseline['critical_paged_pct']}% "
            f"to {now['critical_paged_pct']}%"
        )
    drop = baseline["detected_pct"] - (now["detected_pct"] or 0)
    if drop > MAX_DETECTION_DROP_PCT:
        reasons.append(
            f"fault detection dropped {drop:.1f} points, more than the allowed "
            f"{MAX_DETECTION_DROP_PCT}"
        )
    if report["ai"]["missing"]:
        reasons.append(f"{report['ai']['missing']} alerts have no AI note")
    base_acc, acc = baseline.get("ai_cause_accuracy_pct"), now["ai_cause_accuracy_pct"]
    if base_acc is not None and acc is not None:
        drop = base_acc - acc
        if drop > MAX_AI_ACCURACY_DROP_PCT:
            reasons.append(
                f"AI cause accuracy dropped {drop:.1f} points ({base_acc}% -> {acc}%)"
            )
    base_cost, cost = (
        baseline.get("ai_cost_per_alert_usd"),
        now["ai_cost_per_alert_usd"],
    )
    if base_cost and cost is not None:
        increase = (cost - base_cost) / base_cost * 100
        if increase > MAX_COST_INCREASE_PCT:
            reasons.append(
                f"AI cost per alert rose {increase:.1f}% "
                f"(${base_cost:.5f} -> ${cost:.5f})"
            )
    return {"passed": not reasons, "reasons": reasons}
