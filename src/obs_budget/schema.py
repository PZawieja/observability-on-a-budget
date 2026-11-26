CAUSES = [
    "late_load",
    "partial_load",
    "duplicate_load",
    "schema_change",
    "null_spike",
    "unit_change",
    "calendar_effect",
    "noise",
]

NOTE_FIELDS = ["alert_id", "likely_cause", "note", "check_first", "related_alert_ids"]

OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "notes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "alert_id": {"type": "string"},
                    "likely_cause": {"type": "string", "enum": CAUSES},
                    "note": {"type": "string"},
                    "check_first": {"type": "string"},
                    "related_alert_ids": {"type": "array", "items": {"type": "string"}},
                },
                "required": NOTE_FIELDS,
                "additionalProperties": False,
            },
        }
    },
    "required": ["notes"],
    "additionalProperties": False,
}


class InvalidOutput(ValueError):
    pass


def validate(output: dict, alert_ids: list[str]) -> list[dict]:
    notes = output.get("notes")
    if not isinstance(notes, list):
        raise InvalidOutput("notes is not a list")
    expected = set(alert_ids)
    seen = [n.get("alert_id") for n in notes]
    if sorted(seen) != sorted(expected):
        missing, extra = expected - set(seen), set(seen) - expected
        raise InvalidOutput(f"alert ids differ: missing {missing}, extra {extra}")
    for n in notes:
        if set(n) != set(NOTE_FIELDS):
            raise InvalidOutput(f"fields differ for {n.get('alert_id')}")
        if n["likely_cause"] not in CAUSES:
            raise InvalidOutput(f"unknown cause {n['likely_cause']!r}")
        n["related_alert_ids"] = sorted(
            {r for r in n["related_alert_ids"] if r in expected} - {n["alert_id"]}
        )
    return sorted(notes, key=lambda n: n["alert_id"])
