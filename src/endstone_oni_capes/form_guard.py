"""Read-only form handoff latch; safe to call from Endstone's packet thread.

A native menu transition must yield when a different plugin opens a form. This code
never cancels a packet, rewrites form JSON, logs titles/content, or calls game
APIs. Menu cleanup is done by NativeForms on the main server thread. The expected
signature is one use and short lived, not a generic title-prefix exemption.
"""
from __future__ import annotations
from dataclasses import dataclass
import json
import threading
import time
from .binary import Reader

MODAL_FORM_REQUEST = 100
MAX_FORM_BYTES = 1024 * 1024
MAX_TITLE_CHARS = 256
MAX_RAWTEXT_PARTS = 32


def literal_title(value: object) -> str | None:
    """Read a literal title without evaluating client-only text components.

    Endstone 0.11.11 FormCodec wraps even plain string Message values as
    {"rawtext": [{"text": value}]}. Older/direct senders may use a string.
    Keep exact characters: no trimming, formatting removal, localization,
    selectors, scores or broad wardrobe-prefix exceptions. Only bounded literal
    components can satisfy the one-use expectation set before our own send.
    """
    if isinstance(value, str):
        return value if len(value) <= MAX_TITLE_CHARS else None
    if not isinstance(value, dict) or set(value) != {"rawtext"}:
        return None
    parts = value["rawtext"]
    if not isinstance(parts, list) or not 1 <= len(parts) <= MAX_RAWTEXT_PARTS:
        return None
    result: list[str] = []
    length = 0
    for part in parts:
        if not isinstance(part, dict) or set(part) != {"text"}:
            return None
        segment = part["text"]
        if not isinstance(segment, str):
            return None
        length += len(segment)
        if length > MAX_TITLE_CHARS:
            return None
        result.append(segment)
    return "".join(result)


def form_signature(payload: bytes) -> tuple[str, str] | None:
    """Inspect bounded Form ID + Form UI JSON; malformed data is never rewritten."""
    try:
        if len(payload) > MAX_FORM_BYTES:
            return None
        reader = Reader(payload)
        reader.varuint()
        document = json.loads(reader.text(MAX_FORM_BYTES))
        reader.finish()
        if not isinstance(document, dict):
            return None
        kind, title = document.get('type'), literal_title(document.get('title'))
        if kind not in ('form', 'custom_form', 'modal') or title is None:
            return None
        # Unsupported/localized or oversized titles yield to that form. Its
        # original JSON is never modified and its content is never retained.
        return kind, title
    except (ValueError, TypeError, RecursionError, UnicodeError):
        return None


@dataclass
class _State:
    expected: tuple[str, str] | None = None
    deadline: float = 0.0
    interrupted: bool = False


class FormHandoff:
    def __init__(self, clock=time.monotonic):
        self._lock = threading.Lock()
        self._states: dict[str, _State] = {}
        self._clock = clock

    def watch(self, who: str) -> None:
        with self._lock:
            self._states.setdefault(who, _State())

    def expect(self, who: str, kind: str, title: str) -> bool:
        with self._lock:
            state = self._states.setdefault(who, _State())
            if state.interrupted:
                return False
            state.expected = (kind, title)
            state.deadline = self._clock() + 5.0
            return True

    def observe(self, who: str, payload: bytes) -> None:
        # Hold the lock through this bounded parse so a concurrent explicit
        # re-entry cannot make an old packet interrupt a newly opened session.
        with self._lock:
            state = self._states.get(who)
            if state is None or state.interrupted:
                return
            signature = form_signature(payload)
            own = (state.expected is not None and self._clock() <= state.deadline
                   and signature == state.expected)
            state.expected = None
            if not own:
                state.interrupted = True

    def interrupted(self, who: str) -> bool:
        with self._lock:
            state = self._states.get(who)
            return bool(state and state.interrupted)

    def interrupted_players(self) -> tuple[str, ...]:
        with self._lock:
            return tuple(who for who, state in self._states.items() if state.interrupted)

    def forget(self, who: str) -> None:
        with self._lock:
            self._states.pop(who, None)

    def clear(self) -> None:
        with self._lock:
            self._states.clear()
