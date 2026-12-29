"""Atomic, local-only storage for preferences, not player skin images."""
from __future__ import annotations
import json
import os
from pathlib import Path
import tempfile


def atomic_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(value, stream, indent=2, ensure_ascii=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def read_json(path: Path, maximum: int = 4 * 1024 * 1024):
    if path.stat().st_size > maximum:
        raise ValueError(f"{path.name} exceeds its size limit")
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


class Preferences:
    def __init__(self, path: Path):
        self.path = path
        data = read_json(path) if path.exists() else {"version": 1, "players": {}}
        if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("players"), dict):
            raise ValueError("invalid preference file; original file left untouched")
        self.players = data["players"]
        for key, value in self.players.items():
            if not isinstance(key, str) or not isinstance(value, str):
                raise ValueError("invalid selection record; original file left untouched")

    def get(self, identity: str) -> str | None:
        return self.players.get(identity)

    def set(self, identity: str, choice: str | None) -> None:
        updated = dict(self.players)
        if choice is None:
            updated.pop(identity, None)
        else:
            updated[identity] = choice
        # Commit disk first. A failed write must not falsely report a saved selection.
        atomic_json(self.path, {"version": 1, "players": updated})
        self.players = updated
