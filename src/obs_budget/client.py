import json
import os
import time
from collections.abc import Callable
from dataclasses import dataclass

from . import config
from .prompts import Prompt
from .schema import OUTPUT_SCHEMA, InvalidOutput, validate


@dataclass(frozen=True)
class Result:
    custom_id: str
    status: str
    notes: list[dict] | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    error: str | None = None


def has_credentials() -> bool:
    return bool(
        os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")
    )


def build_params(prompt: Prompt, payload_json: str) -> dict:
    # Alert fields carry table and column names from upstream systems, so the
    # payload goes in the user turn as tagged data, never as instructions.
    return {
        "model": prompt.model,
        "max_tokens": config.MAX_TOKENS,
        "system": prompt.system,
        "thinking": {"type": "between_tools"},
        "output_config": {
            "effort": "low",
            "format": {"type": "json_schema", "schema": OUTPUT_SCHEMA},
        },
        "messages": [
            {"role": "user", "content": f"<alerts>\n{payload_json}\n</alerts>"}
        ],
    }


def alert_ids_of(params: dict) -> list[str]:
    content = params["messages"][0]["content"]
    payload = json.loads(content.removeprefix("<alerts>\n").removesuffix("\n</alerts>"))
    return [a["alert_id"] for a in payload["alerts"]]


def parse_message(custom_id: str, message, alert_ids: list[str]) -> Result:
    usage = message.usage
    tokens = {
        "input_tokens": usage.input_tokens,
        "output_tokens": usage.output_tokens,
    }
    if message.stop_reason != "end_turn":
        return Result(custom_id, "errored", error=message.stop_reason, **tokens)
    text = next((b.text for b in message.content if b.type == "text"), "")
    try:
        notes = validate(json.loads(text), alert_ids)
    except (json.JSONDecodeError, InvalidOutput) as exc:
        return Result(custom_id, "errored", error=f"invalid output: {exc}", **tokens)
    return Result(custom_id, "succeeded", notes=notes, **tokens)


class BatchClient:
    mode = "batch"

    def __init__(self, client=None, poll_seconds: int = config.POLL_SECONDS):
        import anthropic

        self.client = client or anthropic.Anthropic()
        self.poll_seconds = poll_seconds

    def run(
        self, requests: dict[str, dict], log: Callable[[str], None] = print
    ) -> tuple[str, list[Result]]:
        batch = self.client.messages.batches.create(
            requests=[{"custom_id": cid, "params": p} for cid, p in requests.items()]
        )
        log(f"batch {batch.id} submitted with {len(requests)} requests")
        while batch.processing_status != "ended":
            time.sleep(self.poll_seconds)
            batch = self.client.messages.batches.retrieve(batch.id)
            c = batch.request_counts
            log(
                f"  {batch.processing_status}: {c.processing} processing, "
                f"{c.succeeded} succeeded, {c.errored} errored"
            )
        results = []
        for item in self.client.messages.batches.results(batch.id):
            ids = alert_ids_of(requests[item.custom_id])
            if item.result.type == "succeeded":
                results.append(parse_message(item.custom_id, item.result.message, ids))
            else:
                error = getattr(item.result, "error", None)
                results.append(
                    Result(item.custom_id, item.result.type, error=str(error or ""))
                )
        return batch.id, results


class SyncClient:
    mode = "sync"

    def __init__(self, client=None):
        import anthropic

        self.client = client or anthropic.Anthropic()
        self._api_error = anthropic.APIError

    def run(
        self, requests: dict[str, dict], log: Callable[[str], None] = print
    ) -> tuple[None, list[Result]]:
        results = []
        for i, (cid, params) in enumerate(requests.items(), 1):
            try:
                message = self.client.messages.create(**params)
                results.append(parse_message(cid, message, alert_ids_of(params)))
            except self._api_error as exc:
                results.append(Result(cid, "errored", error=str(exc)))
            log(f"  {i}/{len(requests)} done")
        return None, results


def fake_cause(alert: dict, day_of_month: int) -> str:
    monitor, z = alert["monitor"], alert.get("z_score") or 0
    if monitor == "freshness":
        return "late_load"
    if monitor == "uniqueness":
        return "duplicate_load"
    if monitor == "schema":
        return "schema_change"
    if monitor == "null_rate":
        return "null_spike"
    if alert["upstream_failing"]:
        return "late_load"
    if day_of_month == 1 and z > 0:
        return "calendar_effect"
    if monitor == "variance" and abs(z) > 20:
        return "unit_change"
    if monitor == "volume":
        return "partial_load" if z < 0 else "duplicate_load"
    return "noise"


class FakeClient:
    """Deterministic rule-of-thumb notes for tests; never calls the API."""

    def __init__(self, mode: str = "batch", fail: set[str] | None = None):
        self.mode = mode
        self.fail = fail or set()
        self.sent: list[str] = []

    def run(self, requests: dict[str, dict], log: Callable[[str], None] = print):
        results = []
        for cid, params in requests.items():
            self.sent.append(cid)
            if cid in self.fail:
                results.append(Result(cid, "expired"))
                continue
            content = params["messages"][0]["content"]
            payload = json.loads(
                content.removeprefix("<alerts>\n").removesuffix("\n</alerts>")
            )
            notes = [
                {
                    "alert_id": a["alert_id"],
                    "likely_cause": fake_cause(a, payload["day_of_month"]),
                    "note": f"{a['monitor']} alert on {a['table']}.",
                    "check_first": f"Look at the {a['table']} load for this day.",
                    "related_alert_ids": [],
                }
                for a in payload["alerts"]
            ]
            results.append(Result(cid, "succeeded", notes, len(content) // 3, 60))
        return ("fake-batch" if self.mode == "batch" else None), results
