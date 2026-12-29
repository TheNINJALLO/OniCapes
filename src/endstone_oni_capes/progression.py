"""Server-owned reward tracks. Only the manager and the game thread write scores."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from importlib.resources import files
import json
import math
import re
from threading import RLock
import time

from .storage import atomic_json, read_json


HOURS = (25, 50, 100, 250)
SLOTS = ((0, 1), (25, 2), (100, 3), (250, 5))
REDESIGN = 30 * 86400
SETTINGS = {
    "version": 1, "enabled": True, "idle_seconds": 120,
    "seasons": ["calendar"], "holidays": ["calendar"],
    "communities": ["exiled", "dominion", "midgard"],
    "objectives": {},
}
# Fixed dates are inclusive UTC. Movable festivals can be opened by ID.
WINDOWS = {"new_year": (101, 107), "valentine_s_day": (208, 214),
           "st_patrick_s_day": (311, 317), "earth_day": (416, 422),
           "cinco_de_mayo": (501, 505), "independence_day": (701, 707),
           "halloween": (1025, 1031), "day_of_the_dead": (1101, 1102),
           "christmas": (1220, 1226), "yule_winter_solstice": (1227, 1231)}
QUESTS = {
    "winter": (("Place a campfire", "place:campfire", 1),
               ("Chop spruce logs", "break:spruce_log", 16), ("Walk on ice", "ice", 100)),
    "spring": (("Plant saplings", "place:sapling", 12), ("Plant flowers", "place:flower", 8),
               ("Explore on foot", "walk", 500)),
    "summer": (("Collect sand", "break:sand", 32), ("Place lanterns", "place:lantern", 4),
               ("Explore on foot", "walk", 1000)),
    "autumn": (("Harvest pumpkins", "break:pumpkin", 16), ("Chop oak logs", "break:oak_log", 16),
               ("Build with planks", "place:planks", 32)),
    "exiled": (("Mine iron ore", "break:iron_ore", 16), ("Place a furnace", "place:furnace", 1),
               ("Place stone bricks", "place:stone_bricks", 64)),
    "dominion": (("Mine stone", "break:stone", 64), ("Build with planks", "place:planks", 64),
                 ("Explore on foot", "walk", 1500)),
    "midgard": (("Chop spruce logs", "break:spruce_log", 32), ("Place lanterns", "place:lantern", 8),
                ("Build with planks", "place:planks", 48)),
}
FESTIVAL = (("Place decorations", "place:wool", 16), ("Place lanterns", "place:lantern", 5),
            ("Explore on foot", "walk", 750))


@dataclass(frozen=True)
class Pack:
    key: str
    title: str
    group: str
    ids: tuple[str, ...]
    hours: int = 0


def _packs():
    # Resolve membership from shipped art. Editable catalogue names cannot grant access.
    raw = json.loads(files(__package__).joinpath("assets/catalogue.json").read_text("utf8"))["capes"]
    ids = [v["id"] for v in raw]
    yield Pack("kingdom", "The Kingdom", "kingdom", tuple(ids[40:45]))
    for group, start, end, size in (("seasons", 260, 300, 10), ("communities", 45, 60, 5),
                                    ("holidays", 60, 260, 10)):
        for i in range(start, end, size):
            title = raw[i]["category"].split("|")[-1].strip()
            key = re.sub("[^a-z0-9]+", "_", title.lower()).strip("_")
            yield Pack(key, title, group, tuple(ids[i:i+size]))
    for i, name in enumerate(("First light", "Deep roots", "Wayfarer", "Nightfall")):
        yield Pack("originals_" + str(HOURS[i]), name, "originals", tuple(ids[i*10:i*10+10]), HOURS[i])


PACKS = {pack.key: pack for pack in _packs()}
BY_CAPE = {key: pack for pack in PACKS.values() for key in pack.ids}
EVENTS = {key for key, p in PACKS.items() if p.group in ("holidays", "seasons", "communities")}


def settings(root):
    path = root / "progression.json"
    if not path.exists():
        atomic_json(path, SETTINGS)
    data = read_json(path, 65536)
    if (not isinstance(data, dict) or set(data) != set(SETTINGS) or data["version"] != 1 or
            type(data["enabled"]) is not bool or type(data["idle_seconds"]) is not int or
            not 10 <= data["idle_seconds"] <= 600 or not isinstance(data["objectives"], dict)):
        raise ValueError("invalid progression.json settings")
    for group in ("seasons", "holidays", "communities"):
        choices = {p.key for p in PACKS.values() if p.group == group}
        if group != "communities":
            choices.add("calendar")
        if not isinstance(data[group], list) or any(not isinstance(k, str) or k not in choices for k in data[group]):
            raise ValueError("unknown progression track in " + group)
    for key, rows in data["objectives"].items():
        if key not in EVENTS or not isinstance(rows, list) or len(rows) != 3:
            raise ValueError("each event needs three objectives")
        for row in rows:
            if (not isinstance(row, list) or len(row) != 3 or not isinstance(row[0], str)
                    or not re.fullmatch(r"[A-Za-z0-9 /'-]{1,30}", row[0]) or not isinstance(row[1], str)
                    or not re.fullmatch(r"walk|ice|(?:break|place|event):[a-z0-9_]{1,48}", row[1])
                    or type(row[2]) is not int or not 1 <= row[2] <= 99999):
                raise ValueError("invalid objective in " + key)
    return data


def slots(seconds, bonus=False):
    return max(total for h, total in SLOTS if seconds >= h * 3600) + int(bonus)


@dataclass
class Activity:
    at: float
    last_active: float | None = None
    position: tuple | None = None
    fractions: dict = field(default_factory=dict)


def _empty():
    return {"seconds": 0, "bonus": False, "saved": "", "scores": {}, "earned": [], "seen": []}


class Progress:
    def __init__(self, root, lock: RLock, identity, *, clock=time.monotonic):
        self.lock, self.clock = lock, clock
        self.config = settings(root)
        self.path = root / "progress.json"
        self.live = {}
        self.dirty = False
        self.last_save = clock()
        self._day = None
        self.users = {}
        if self.path.exists():
            data = read_json(self.path, 64 * 1024 * 1024)
            if (not isinstance(data, dict) or data.get("version") != 1 or
                    not isinstance(data.get("players"), dict) or len(data["players"]) > 10000):
                raise ValueError("invalid progress.json")
            for who, user in data["players"].items():
                identity(who)
                if isinstance(user, dict):
                    user.setdefault("seen", [])
                if (not isinstance(user, dict) or user.keys() != _empty().keys()
                        or type(user["seconds"]) is not int or user["seconds"] < 0
                        or type(user["bonus"]) is not bool or (user["saved"] and user["saved"] not in BY_CAPE)
                        or not isinstance(user["earned"], list) or not set(user["earned"]) <= EVENTS
                        or not isinstance(user["seen"], list) or not set(user["seen"]) <= PACKS.keys()
                        or not isinstance(user["scores"], dict) or not user["scores"].keys() <= EVENTS
                        or any(not isinstance(v, list) or len(v) != 3 or any(type(x) is not int or x < 0 for x in v)
                               for v in user["scores"].values())):
                    raise ValueError("invalid player progress record")
            self.users = data["players"]
        else:
            old = root / "players.json"
            if old.exists():
                from .storage import Preferences
                for who, choice in Preferences(old).players.items():
                    if choice in BY_CAPE:
                        self._user(identity(who))["saved"] = choice
            self.flush(force=True)

    def _user(self, who):
        if who not in self.users:
            if len(self.users) >= 10000:
                raise ValueError("progress directory is full")
            self.users[who] = _empty()
        return self.users[who]

    def configure(self, config):
        self.config = config
        self._day = None
        self.live.clear()

    def objectives(self, key):
        return self.config["objectives"].get(key, QUESTS.get(key, FESTIVAL))

    def active(self, now=None):
        today = (now or datetime.now(timezone.utc)).date()
        if self._day != today:
            season = ("winter", "spring", "summer", "autumn")[(today.month % 12)//3]
            day = today.month*100 + today.day
            active = set(self.config["communities"])
            for group in ("seasons", "holidays"):
                active.update(self.config[group])
            active.discard("calendar")
            if "calendar" in self.config["seasons"]:
                active.add(season)
            if "calendar" in self.config["holidays"]:
                active.update(k for k, (start, end) in WINDOWS.items() if start <= day <= end)
            self._active = frozenset(active)
            self._day = today
        return self._active

    def allowed(self, who, cape_id):
        if not self.config["enabled"]:
            return True
        pack = BY_CAPE.get(cape_id)
        if pack is None:
            return False
        if pack.group == "kingdom":
            return True
        u = self.users.get(who)
        return bool(u and (cape_id == u["saved"] or pack.key in u["earned"] or
                           (pack.hours and u["seconds"] >= pack.hours * 3600)))

    def count(self, who):
        u = self.users.get(who) or _empty()
        return slots(u["seconds"], u["bonus"]) if self.config["enabled"] else 5 + int(u["bonus"])

    def unread(self, who):
        with self.lock:
            u = self.users.get(who) or _empty()
            return [p.key for p in PACKS.values() if p.key not in u["seen"] and
                    (p.key in u["earned"] or (p.hours and u["seconds"] >= p.hours*3600))]

    def mark_seen(self, who, key):
        with self.lock:
            if key in self.unread(who):
                self._user(who)["seen"].append(key)
                self.dirty = True

    def status(self, who):
        with self.lock:
            u = self.users.get(who) or _empty()
            return {"seconds": u["seconds"], "slots": self.count(who), "bonus": u["bonus"],
                    "earned": list(u["earned"]), "scores": {k: list(v) for k, v in u["scores"].items()},
                    "active": sorted(self.active())}

    def flush(self, *, force=False):
        with self.lock:
            now = self.clock()
            if not force and (not self.dirty or now-self.last_save < 60):
                return
            self.last_save = now
            atomic_json(self.path, {"version": 1, "players": self.users})
            self.dirty = False

    def _advance(self, u, key, index, amount):
        if key in u["earned"]:
            return False
        goals = self.objectives(key)
        scores = u["scores"].setdefault(key, [0, 0, 0])
        if scores[index] >= goals[index][2]:
            return False
        scores[index] = min(goals[index][2], scores[index]+amount)
        self.dirty = True
        if all(n >= row[2] for n, row in zip(scores, goals)):
            u["earned"].append(key)
            return True
        return False

    def award(self, who, key, goal=0):
        """Idempotent staff or plugin completion, including off-calendar events."""
        with self.lock:
            if key != "contest" and (key not in EVENTS or type(goal) is not int or goal not in (0, 1, 2, 3)):
                raise ValueError("use a valid event ID and goal 1, 2 or 3")
            u = self._user(who)
            if key == "contest":
                u["bonus"] = True
            else:
                for i in ([goal-1] if goal else range(3)):
                    self._advance(u, key, i, 99999)
            self.dirty = True
            self.flush(force=True)
            return self.status(who)

    def _signal(self, u, signals, amount):
        for key in self.active():
            if key in u["earned"]:
                continue
            for i, (_, signal, _) in enumerate(self.objectives(key)):
                if signal in signals and self._advance(u, key, i, amount):
                    break

    def action(self, who, signal):
        with self.lock:
            if not self.config["enabled"]:
                return
            now = self.clock()
            self.live.setdefault(who, Activity(now)).last_active = now
            signals = {signal}
            if ":" in signal:
                verb, block = signal.split(":", 1)
                for suffix in ("planks", "wool", "sapling", "stone_bricks", "iron_ore"):
                    if block.endswith("_" + suffix):
                        signals.add(verb + ":" + suffix)
                if block in ("dandelion", "poppy", "cornflower", "allium", "oxeye_daisy", "red_flower",
                             "yellow_flower", "blue_orchid", "azure_bluet", "lily_of_the_valley"):
                    signals.add(verb + ":flower")
                if block == "stonebrick":
                    signals.add(verb + ":stone_bricks")
            self._signal(self._user(who), signals, 1)

    def sample(self, who, position, grounded, on_ice=False):
        """One sample per second. Ignore stationary joins, teleports and long tick gaps."""
        with self.lock:
            if not self.config["enabled"]:
                return
            now = self.clock()
            session = self.live.setdefault(who, Activity(now))
            previous, session.position = session.position, position
            elapsed, session.at = now-session.at, now
            if previous is None or elapsed <= 0 or elapsed > 5 or previous[0] != position[0]:
                return
            distance = math.dist(previous[1:], position[1:])
            u = self._user(who)
            if .15 < distance <= 12 * elapsed:
                session.last_active = now
                if grounded:
                    horizontal = math.dist(previous[1:3], position[1:3])
                    for key in (("walk", "ice") if on_ice else ("walk",)):
                        meters = session.fractions.get(key, 0) + horizontal
                        session.fractions[key] = meters % 1
                        if meters >= 1:
                            self._signal(u, {key}, int(meters))
            if session.last_active is not None and now-session.last_active <= self.config["idle_seconds"]:
                value = session.fractions.get("time", 0) + elapsed
                session.fractions["time"] = value % 1
                if value >= 1:
                    u["seconds"] += int(value)
                    self.dirty = True

    def forget(self, who):
        with self.lock:
            self.live.pop(who, None)
