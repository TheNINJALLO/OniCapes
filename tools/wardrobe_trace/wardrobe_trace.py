"""Passive Endstone packet inventory for a one-player test server.

Use the console to mark the step immediately before a UI action. No packet
is injected, modified, or cancelled. Only packet numbers, counts, payload
sizes and elapsed time are written to the report. No player data is stored.
"""
import json
import re
from threading import Lock
from time import monotonic

from endstone.command import ConsoleCommandSender
from endstone.event import event_handler, EventPriority, PacketReceiveEvent, PacketSendEvent
from endstone.plugin import Plugin


class WardrobeTrace(Plugin):
    api_version = "0.11"
    commands = {
        "wardtrace": {
            "description": "Mark a test phase or stop and write the UI packet inventory.",
            "usages": ["/wardtrace <phase: string>"],
            "permissions": ["oni.trace.console"],
        }
    }
    permissions = {"oni.trace.console": {"description": "Local trace control.", "default": "op"}}

    def on_enable(self):
        self.lock = Lock()
        self.start = None
        self.phases = []
        self.register_events(self)

    def _record(self, direction, event):
        with self.lock:
            if self.start is None or monotonic() - self.start > 180:
                return
            ident = str(event.packet_id)
            size = len(event.payload)
            stats = self.phases[-1][direction].setdefault(ident, [0, size, size])
            stats[0] += 1
            stats[1] = min(stats[1], size)
            stats[2] = max(stats[2], size)

    @event_handler(priority=EventPriority.MONITOR)
    def incoming(self, event: PacketReceiveEvent):
        self._record("to_server", event)

    @event_handler(priority=EventPriority.MONITOR)
    def outgoing(self, event: PacketSendEvent):
        self._record("to_player", event)

    def on_command(self, sender, command, args):
        if not isinstance(sender, ConsoleCommandSender):
            return False
        if len(args) != 1 or not re.fullmatch("[a-z][a-z0-9_]{0,39}", args[0]):
            return False
        name = args[0]
        if name != "stop" and len(self.server.online_players) != 1:
            self.logger.warning("Use one local test player.")
            return True
        with self.lock:
            now = monotonic()
            if self.start is not None:
                self.phases[-1]["seconds"] = round(min(180, now - self.start), 3)
            self.start = None
            if name != "stop":
                if len(self.phases) >= 64:
                    self.logger.warning("Trace full. Stop the trace before starting another.")
                    return True
                self.phases.append(dict(name=name, to_server={}, to_player={}))
                self.start = now
            report = {"protocol": self.server.protocol_version, "server": self.server.minecraft_version,
                      "values": ["count", "smallest_payload_bytes", "largest_payload_bytes"],
                      "phases": self.phases}
            raw = json.dumps(report, indent=2) + "\n"
            if name == "stop":
                self.phases = []
        self.data_folder.mkdir(exist_ok=True, parents=True)
        path = self.data_folder / "trace.json"
        path.write_text(raw, encoding="utf8")
        self.logger.info("UI trace " + name)
        return True
