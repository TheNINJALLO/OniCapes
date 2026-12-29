"""Oni's server-side wardrobe data and selection hook.

The stock presenter uses a private world-space scene on the game thread.
The stock Bedrock 2259 protocol has no custom Persona list transport.
This module never sends a store redirect or substitutes a server form.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from secrets import token_hex
from time import monotonic
from typing import Callable

from .navigation import View, matching, normalize_query
from .runtime_compat import PROTOCOL


@dataclass(frozen=True, slots=True)
class CapeEntry:
    id: str
    name: str
    category: str
    digest: str
    width: int
    height: int
    rgba: bytes
    description: str = ""
    author: str = ""


@dataclass(frozen=True, slots=True)
class Catalogue:
    entries: tuple[CapeEntry, ...]
    equipped: str | None
    landing: str = "gallery"


@dataclass(slots=True)
class _Session:
    token: str
    expiry: float
    digests: dict[str, str]


class WardrobeAPI:
    """All methods must run on the Endstone server thread."""

    def __init__(self, plugin, clock=monotonic):
        self.plugin = plugin
        self.clock = clock
        self._present = None
        self._dismiss = None
        self._sessions: dict[str, _Session] = {}

    @property
    def bound(self):
        return self._present is not None

    def bind(self, present: Callable, dismiss: Callable | None = None) -> Callable[[], None]:
        """Register a presenter and optional dismiss(who, token) lifecycle hook."""
        if not callable(present) or (dismiss is not None and not callable(dismiss)):
            raise TypeError("Wardrobe hooks must be callable")
        if self.bound:
            raise RuntimeError("A wardrobe presenter is already registered")
        self._present = present
        self._dismiss = dismiss
        binding = self._binding = object()

        def unbind():
            if self._binding is binding:
                self.stop()

        return unbind

    def _available(self, player):
        p = self.plugin
        return (p._running and p._ready and p._protocol == PROTOCOL and p._protocol_ok
                and player.has_permission("oni_capes.use"))

    def catalogue(self, player, query="") -> Catalogue:
        """Expose only artwork this player may wear, with stable IDs."""
        p = self.plugin
        if not self._available(player):
            return Catalogue((), None)
        p._sync_management()
        view = View(kind="capes", query=normalize_query(query))
        entries = tuple(CapeEntry(c.id, c.name, c.category, c.pixels.digest,
                                  c.pixels.width, c.pixels.height, c.pixels.rgba,
                                  c.description, c.author)
                        for c in matching(p.capes.values(), view)
                        if c.enabled and p._allowed(player, c))
        current = p.preferences.get(p._identity(player))
        return Catalogue(entries, current if any(c.id == current for c in entries) else None)

    def open(self, player, query="", *, landing="home") -> bool:
        p = self.plugin
        who = p._who(player)
        self.invalidate(player)
        if not self._available(player) or not self.bound:
            return False
        data = self.catalogue(player, query)
        data = replace(data, landing="filtered" if query else landing)
        token = token_hex(16)
        self._sessions[who] = _Session(token, self.clock() + 120,
                                       {entry.id: entry.digest for entry in data.entries})
        try:
            if self._present(player, token, data) is True:
                return True
        except Exception as exc:
            p.logger.error("Wardrobe presenter failed. " + type(exc).__name__)
        self.close(player, token)
        return False

    def close(self, player, token: str) -> bool:
        who = self.plugin._who(player)
        session = self._sessions.get(who)
        if session is None or type(token) is not str or token != session.token:
            return False
        self._drop(who)
        return True

    def active(self, player, token, *, renew=False):
        session = self._sessions.get(self.plugin._who(player))
        now = self.clock()
        if (not session or token != session.token or now >= session.expiry
                or not self._available(player)):
            return False
        if renew:
            session.expiry = now + 120
        return True

    def select(self, player, token: str, cape_id: str) -> bool:
        """Consume a reply once and recheck current access and previewed pixels."""
        p = self.plugin
        session = self._sessions.get(p._who(player))
        if session is None or not self.close(player, token):
            return False
        if (self.clock() >= session.expiry or not self._available(player)
                or type(cape_id) is not str or cape_id not in session.digests):
            return False
        p._sync_management()
        cape = p.capes.get(cape_id)
        if (not cape or not cape.enabled or not p._allowed(player, cape)
                or cape.pixels.digest != session.digests[cape_id]):
            return False
        return p._select(player, cape_id)

    def invalidate(self, player):
        self._drop(self.plugin._who(player))

    def _drop(self, who):
        session = self._sessions.pop(who, None)
        if session and self._dismiss:
            self._dismiss(who, session.token)

    def stop(self):
        self._present = None
        for who in tuple(self._sessions):
            self._drop(who)
        self._dismiss = None
