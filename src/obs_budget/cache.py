import hashlib
import json
from dataclasses import asdict, dataclass
from pathlib import Path


def cache_key(payload_hash: str, prompt_hash: str, model: str) -> str:
    return hashlib.sha256(f"{payload_hash}|{prompt_hash}|{model}".encode()).hexdigest()


@dataclass(frozen=True)
class Note:
    cache_key: str
    run_id: str
    data_date: str
    prompt_version: str
    prompt_hash: str
    model: str
    alert_id: str
    likely_cause: str
    note: str
    check_first: str
    related_alert_ids: list[str]
    created_at: str


class PromptDrift(RuntimeError):
    pass


class NoteCache:
    """One line per alert note; a day is cached when its cache key has notes."""

    def __init__(self, path: Path):
        self.path = path
        self._by_key: dict[str, list[Note]] = {}
        if path.exists():
            for line in path.read_text().splitlines():
                if line.strip():
                    note = Note(**json.loads(line))
                    self._by_key.setdefault(note.cache_key, []).append(note)

    def __contains__(self, key: str) -> bool:
        return key in self._by_key

    def __len__(self) -> int:
        return sum(len(v) for v in self._by_key.values())

    def get(self, key: str) -> list[Note]:
        return self._by_key.get(key, [])

    def check_drift(self, version: str, prompt_hash: str, model: str) -> None:
        stale = {
            n.prompt_hash
            for notes in self._by_key.values()
            for n in notes
            if n.prompt_version == version and n.model == model
        } - {prompt_hash}
        if stale:
            raise PromptDrift(
                f"prompt {version} changed since it was cached (hash {prompt_hash}, "
                f"cache has {sorted(stale)}). Give the edited prompt a new version "
                "label so old and new notes stay comparable."
            )

    def append(self, notes: list[Note]) -> None:
        new: dict[str, list[Note]] = {}
        for n in notes:
            if n.cache_key not in self._by_key:
                new.setdefault(n.cache_key, []).append(n)
        if not new:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a") as f:
            for group in new.values():
                for n in group:
                    f.write(json.dumps(asdict(n), sort_keys=True) + "\n")
        self._by_key.update(new)
