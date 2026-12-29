"""Thread-safe appearance state, independent from Endstone for offline tests.

Only server-outgoing appearance packets are observed. Unaccepted client skin
requests and login JWTs are never used as authoritative state.
"""
from __future__ import annotations
from collections import Counter, OrderedDict, deque
from dataclasses import dataclass, replace
from hashlib import sha256
from threading import RLock
import time
from .binary import DecodeError
from .protocol import (Skin, ListEntry, CapePixels, PatchOptions, PLAYER_LIST, PLAYER_SKIN,
                       parse_list_packet, parse_skin_packet, make_list_update, make_skin_packet, PROTOCOL, require_codec)


@dataclass
class Capture:
    skin: Skin
    entry: ListEntry | None
    updated: float


class CapeEngine:
    def __init__(self, options: PatchOptions, max_players: int = 128, max_bytes: int = 32 * 1024 * 1024, *, protocol: int = PROTOCOL):
        require_codec(protocol)
        self.protocol = protocol
        self.lock = RLock()
        self.options = options
        self.max_players = max_players
        self.max_bytes = max_bytes
        self.records: OrderedDict[str, Capture] = OrderedDict()
        # Membership, not .get(), distinguishes no override from hiding the cape.
        self.choices: dict[str, CapePixels | None] = {}
        self.modified: dict[str, bytes] = {}
        self.modes: dict[str, str] = {}
        self.dirty: set[str] = set()
        self.stats = Counter()
        self.errors = deque(maxlen=16)
        self.fault = ""
        self.paused = False
        self._consecutive_errors = Counter()
        self._outbound: OrderedDict[tuple[int, bytes], tuple[float, int]] = OrderedDict()

    def memory_bytes(self) -> int:
        with self.lock:
            return sum(len(c.skin.raw) + (len(c.entry.prefix) + len(c.entry.suffix) if c.entry else 0)
                       for c in self.records.values()) + sum(map(len, self.modified.values()))

    def _prune(self):
        while self.records and (len(self.records) > self.max_players or self.memory_bytes() > self.max_bytes):
            who, _ = self.records.popitem(last=False)
            self.modified.pop(who, None)
            self.dirty.discard(who)
            self.stats["cache_evictions"] += 1

    def _capture(self, who: str, skin: Skin, entry: ListEntry | None = None):
        if skin.is_ours:
            self.stats["own_skins_ignored"] += 1
            return
        previous = self.records.get(who)
        changed = previous is None or previous.skin.raw != skin.raw
        if entry is None and previous and previous.entry:
            entry = replace(previous.entry, skin=skin)
        template_added = bool(entry and (previous is None or previous.entry is None))
        self.records[who] = Capture(skin, entry, time.monotonic())
        self.records.move_to_end(who)
        if changed:
            self.modified.pop(who, None)
            self.stats["original_updates"] += 1
        if (changed or template_added) and who in self.choices:
            self.dirty.add(who)
        self._prune()

    def choose(self, who: str, cape: CapePixels | None, *, restore: bool = False):
        with self.lock:
            if restore:
                self.choices.pop(who, None)
            else:
                self.choices[who] = cape
            self.modified.pop(who, None)
            self.dirty.add(who)

    def set_mode(self, who: str, mode: str):
        if mode not in ("auto", "cape_only", "refresh", "preserve"):
            raise ValueError("unknown compatibility mode")
        with self.lock:
            if mode == "auto":
                self.modes.pop(who, None)
            else:
                self.modes[who] = mode
            self.modified.pop(who, None)
            if who in self.choices:
                self.dirty.add(who)

    def options_for(self, who: str) -> PatchOptions:
        with self.lock:
            mode = self.modes.get(who, "auto")
            if mode == "preserve":
                return replace(self.options, repair_asset_capes=False,
                               persona_cape_piece_mode="preserve")
            options = self.options
            # Auto replaces the old cape accessory, not the user's outfit.
            # Legacy codec callers with repair_asset_capes=False retain old behavior.
            if options.repair_asset_capes:
                options = replace(options, persona_cape_piece_mode="remove")
            if mode == "cape_only":
                return replace(options, persona_cape_piece_mode="remove")
            if mode == "refresh":
                return replace(options, preserve_asset_skin_ids=False)
            return options

    def has_choice(self, who: str) -> bool:
        with self.lock:
            return who in self.choices

    def active_ids(self) -> tuple[str, ...]:
        with self.lock:
            return tuple(self.choices)

    def capture_for(self, who: str) -> Capture | None:
        with self.lock:
            return self.records.get(who)

    def drop(self, who: str):
        with self.lock:
            self.records.pop(who, None)
            self.choices.pop(who, None)
            self.modes.pop(who, None)
            self.modified.pop(who, None)
            self.dirty.discard(who)

    def _render(self, who: str, original: bool = False) -> bytes | None:
        record = self.records.get(who)
        if record is None:
            return None
        if original or self.paused or who not in self.choices:
            return record.skin.raw
        options = self.options_for(who)
        if record.skin.persona and not options.allow_persona_skins:
            return record.skin.raw
        if (not record.skin.width or not record.skin.height) and not (record.skin.persona or record.skin.premium):
            return record.skin.raw
        if who not in self.modified:
            self.modified[who] = record.skin.with_cape(self.choices[who], options)
            self._prune()
        return self.modified.get(who)

    def note_own_send(self, packet_id: int, payload: bytes):
        with self.lock:
            key = (packet_id, sha256(payload).digest())
            previous = self._outbound.get(key, (0.0, 0))
            self._outbound[key] = (time.monotonic() + 10, previous[1] + 1)
            self._outbound.move_to_end(key)
            while len(self._outbound) > 1024:
                self._outbound.popitem(last=False)

    def _is_own_send(self, packet_id: int, payload: bytes) -> bool:
        now = time.monotonic()
        while self._outbound and next(iter(self._outbound.values()))[0] < now:
            self._outbound.popitem(last=False)
        key = (packet_id, sha256(payload).digest())
        expires, count = self._outbound.get(key, (0.0, 0))
        if expires < now or count <= 0:
            return False
        if count == 1:
            self._outbound.pop(key, None)
        else:
            self._outbound[key] = (expires, count - 1)
        return True

    def observe(self, packet_id: int, payload: bytes) -> bytes:
        if packet_id not in (PLAYER_LIST, PLAYER_SKIN):
            return payload
        with self.lock:
            if self.fault or self._is_own_send(packet_id, payload):
                return payload
            self.stats[f"seen_{packet_id}"] += 1
            try:
                if packet_id == PLAYER_LIST:
                    packet = parse_list_packet(payload, protocol=self.protocol)
                    # Parse the WHOLE packet before committing any captures or patches.
                    for entry in packet.entries:
                        if entry.skin:
                            self._capture(entry.uuid, entry.skin, entry)
                    changes = {}
                    if not self.paused:
                        for entry in packet.entries:
                            if entry.skin and not entry.skin.is_ours and entry.uuid in self.choices:
                                replacement = self._render(entry.uuid)
                                if replacement is not None:
                                    changes[entry.uuid] = replacement
                    out = packet.encode(changes) if changes else payload
                else:
                    packet = parse_skin_packet(payload, protocol=self.protocol)
                    self._capture(packet.uuid, packet.skin)
                    replacement = None
                    if not self.paused and not packet.skin.is_ours and packet.uuid in self.choices:
                        replacement = self._render(packet.uuid)
                    out = packet.encode(replacement) if replacement is not None else payload
                self._consecutive_errors[packet_id] = 0
                if out != payload:
                    self.stats[f"patched_{packet_id}"] += 1
                return out
            except (DecodeError, ValueError, OverflowError) as exc:
                self.stats["parse_errors"] += 1
                self._consecutive_errors[packet_id] += 1
                message = f"packet {packet_id}: {exc}"
                if not self.errors or self.errors[-1] != message:
                    self.errors.append(message)
                if self._consecutive_errors[packet_id] >= 3:
                    self.fault = "Three consecutive appearance parse failures. Raw-packet writes stopped."
                # Never cancel native packets or return a partially edited one.
                return payload

    def packet_set(self, who: str, *, original: bool = False) -> tuple[tuple[int, bytes], ...]:
        with self.lock:
            if self.fault:
                return ()
            skin = self._render(who, original)
            record = self.records.get(who)
            if skin is None or record is None:
                return ()
            result = []
            if record.entry:
                result.append((PLAYER_LIST, make_list_update(record.entry, skin)))
            result.append((PLAYER_SKIN, make_skin_packet(who, skin,
                names=bool(self.options_for(who).repair_asset_capes and (record.skin.persona or record.skin.premium)),
                old_skin_name=record.skin.skin_id)))
            return tuple(result)

    def drain_dirty(self) -> set[str]:
        with self.lock:
            pending, self.dirty = self.dirty, set()
            return pending

    def configure(self, options: PatchOptions, max_players: int, max_bytes: int):
        with self.lock:
            self.options = options
            self.max_players = max_players
            self.max_bytes = max_bytes
            self.modified.clear()
            self.dirty.update(self.choices)
            self._prune()

    def reset_fault(self):
        with self.lock:
            self.fault = ""
            self._consecutive_errors.clear()
            self.modified.clear()

    def status(self) -> dict:
        with self.lock:
            return {
                "skin_kinds": dict(Counter(c.skin.kind for c in self.records.values())),
                "asset_skins_without_raster": sum((c.skin.persona or c.skin.premium) and not c.skin.width
                                                  for c in self.records.values()),
                "compatibility_modes": dict(Counter(self.modes.values())),
                "paused": self.paused,
                "fault": self.fault,
                "cached_players": len(self.records),
                "selected_players": len(self.choices),
                "cache_bytes": self.memory_bytes(),
                "counters": dict(self.stats),
                "recent_errors": list(self.errors),
            }
