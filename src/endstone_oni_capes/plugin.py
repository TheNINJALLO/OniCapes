"""Endstone integration for Oni Capes.

Appearance parsing stays in the thread-safe engine. Forms, preferences and sends
run on the server thread. Event annotations are concrete Endstone types, not
postponed strings, so Endstone's listener discovery can inspect them directly.
"""
from collections import OrderedDict
from datetime import datetime, timezone
from pathlib import Path
from importlib.resources import files
import json
import math
import random
import shlex
import time

from endstone import Player
from endstone.command import Command, CommandSender
from endstone.event import (event_handler, EventPriority, PacketSendEvent, BlockBreakEvent, BlockPlaceEvent,
                            PlayerJoinEvent, PlayerQuitEvent, PlayerRespawnEvent, PlayerSkinChangeEvent)
from endstone.form import ActionForm, Button
from endstone.plugin import Plugin

from . import __version__
from .catalogue import install_defaults, load_settings, patch_options
from .engine import CapeEngine
from .protocol import PLAYER_LIST, PLAYER_SKIN, parse_list_packet
from .runtime_compat import API_VERSION, PROTOCOL, TARGET_ENDSTONE, TARGET_MINECRAFT, runtime_info, select_codec
from .storage import Preferences, atomic_json
from .management import CatalogueManager, valid_id
from .backend import Backend, install_backend_files, load_backend_config
from . import admin_ui
from .auth import StaffAuth
from .pack_retirement import PackFreeMode
from .cape_images import CapeImages
from .native_forms import NativeForms
from .access_profile import BASE_GROUP, install_restricted_profile, summary as base_summary
from .cape_status import selection_blocker
from .form_guard import MODAL_FORM_REQUEST
from .wardrobe import WardrobeAPI
from .studio import Studio


class OniCapes(Plugin):
    api_version = API_VERSION
    commands = {
        "capes": {
            "description": "Choose a server cape, hide it or restore your own.",
            "usages": ["/capes [args: message]"],
            "aliases": ["cape"],
            "permissions": ["oni_capes.use"],
        },
        "capesadmin": {
            "description": "Oni Capes diagnostics and administration.",
            "usages": ["/capesadmin [args: message]"],
            "permissions": ["oni_capes.admin"],
        },
    }
    permissions = {
        "oni_capes.use": {"description": "Use the cape selector.", "default": True},
        "oni_capes.admin": {"description": "Administer Oni Capes.", "default": "op"},
    }

    def on_enable(self):
        self.wardrobe = WardrobeAPI(self)
        self.studio = None
        self._backend = None
        self.native_forms = None
        self.publisher = None
        self.staff = None
        self._workflow_ticks = 0
        self._staff_pending_seen = {}
        self._notice_ack_queue = {}
        self._last_publisher_state = ""
        self._management_revision = -1
        self._access_ticks = 0
        self._ready = False
        self._running = False
        self._startup_error = ""
        self._protocol_ok = False
        self._protocol = -1
        self._listed_for = OrderedDict()
        self._pending = OrderedDict()
        self._cooldowns = {}
        self._asset_refresh_tasks = {}
        self._last_fault = ""
        self._tick_task = None
        self.root = Path(self.data_folder)
        try:
            migrations = install_defaults(self.root)
            for message in migrations:
                self.logger.info(message)
            self.settings = load_settings(self.root)
            self.manager = CatalogueManager(self.root, enable_progression=True)
            self.logger.info(install_restricted_profile(self.manager))
            self.capes = self.manager.wearables()
            if self.manager.progress.config["enabled"]:
                self.logger.info("Progression enabled. Kingdom starter set, active play rewards and private design slots.")
            self._preview_ids = {c["id"] for c in json.loads(files("endstone_oni_capes").joinpath("assets/catalogue.json").read_text())["capes"]}
            install_backend_files(self.root)
            try:
                retirement = PackFreeMode(self.root)
                self.publisher = CapeImages(self.root, self.manager.live_capes, retirement)
            except (ValueError, OSError) as exc:
                self.logger.error("Cape artwork publishing needs attention; native menus stay active: " + str(exc))
            self.preferences = Preferences(self.root / "players.json")
            self.compatibility = Preferences(self.root / "compatibility.json")
            self._protocol = int(self.server.protocol_version)
            self._codec_protocol = select_codec(self.root, self._protocol, self.server)
            self._protocol_ok = self._codec_protocol is not None
            self.engine = CapeEngine(
                patch_options(self.settings), self.settings["max_cached_players"],
                self.settings["max_cache_mebibytes"] * 1024 * 1024,
                protocol=self._codec_protocol or PROTOCOL)
            self.engine.paused = not self.settings["enabled"]
            self.native_forms = NativeForms(self)
            self.register_events(self)
            if self._protocol == PROTOCOL and self._codec_protocol == PROTOCOL:
                self.studio = Studio(self)
                self.register_events(self.studio)
            self._ready = self._running = True
            self._tick_task = self.server.scheduler.run_task(self, self._tick, delay=1, period=2)
            for player in self.server.online_players:
                self.manager.remember(self._identity(player), player.name)
                self._load_saved(player)
                self._schedule_bootstrap(str(player.unique_id), 20)
            try:
                self.staff = StaffAuth(self.root)
                config = load_backend_config(self.root)
                if config["enabled"]:
                    self._backend = Backend(self.root, self.manager, config, auth=self.staff, publisher=self.publisher)
                    self.logger.info(f"TK cape backend listening on {config['host']}:{config['port']} (private HTTP upstream).")
            except (OSError, ValueError) as exc:
                self.logger.error("Backend not started; in-game capes remain available: " + str(exc))
            self.logger.info(f"Oni Capes {__version__}: {len(self.capes)} cape textures loaded.")
            self.logger.info("Creator Studio /creator; staff login /admin. Initial private credentials: admin-login.txt. Configure HTTPS public_origin for player access.")
            self.logger.info(f"Data directory: {self.root.resolve()}")
            if self.studio:
                self.logger.info("Private 3D wardrobe enabled on /capes. Waiting for camera presets.")
            if self.publisher and self.publisher.snapshot().get("legacy_ui_at_startup"):
                self.logger.warning("Old Oni UI loaded. Check capesadmin pack status and restart after texture-only sync.")
            if self.publisher and self.publisher.snapshot().get("cleanup_state") == "needs_attention":
                self.logger.warning("Legacy cape pack cleanup: " + self.publisher.snapshot().get("error", ""))
            self.logger.info(f"BDS {self.server.minecraft_version}; protocol {self._protocol}; selected codec {self._codec_protocol}. Target Endstone {TARGET_ENDSTONE} (API {API_VERSION}).")
            if not self._protocol_ok:
                self.logger.error("UNSUPPORTED PROTOCOL: appearance capture and packet writes are disabled. "
                                  f"Use capesadmin status/report. This build targets BDS {TARGET_MINECRAFT}, protocol {PROTOCOL} and Endstone {TARGET_ENDSTONE}.")
            elif self._codec_protocol == PROTOCOL:
                self.logger.info(f"Appearance codec {PROTOCOL} enabled. Malformed packets still trip the safety stop.")
            elif self._codec_protocol == 2225:
                self.logger.warning("EXPERIMENTAL PROTOCOL 2225: disposable staging opt-in; live appearance compatibility is unverified.")
            else:
                self.logger.warning("TEST BUILD: expanded Character Creator/Marketplace handling enabled. "
                                    "Non-classic rendering still needs live wearer/viewer verification.")
        except Exception as exc:
            self._ready = self._running = False
            if self._tick_task:
                self._tick_task.cancel()
            if self._backend:
                self._backend.stop()
                self._backend = None
            if self.publisher:
                self.publisher.stop()
            self._startup_error = f"{type(exc).__name__}: {exc}"
            self.logger.error("Oni Capes startup stopped without enabling packet writes: " + self._startup_error)

    @staticmethod
    def _who(player):
        return str(player.unique_id)

    @staticmethod
    def _identity(player):
        xuid = str(player.xuid or "").strip()
        return "xuid:" + xuid if xuid else "uuid:" + str(player.unique_id)

    @staticmethod
    def _tell(sender, message):
        sender.send_message("§6[Oni Capes] §r" + message)

    def _online(self):
        return {str(p.unique_id): p for p in self.server.online_players}

    def _allowed(self, player, cape):
        return (player.has_permission("oni_capes.use") and
                self.manager.allowed(self._identity(player), cape, player.has_permission,
                                     operator_base=getattr(player, "is_op", False) is True))

    def _load_saved(self, player):
        who = self._who(player)
        saved = self.preferences.get(self._identity(player))
        mode = self.compatibility.get(self._identity(player)) or "auto"
        self.engine.set_mode(who, mode if mode in ("auto", "cape_only", "refresh", "preserve") else "auto")
        if not player.has_permission("oni_capes.use"):
            self.engine.choose(who, None, restore=True)
        elif saved == "none":
            self.engine.choose(who, None)
        elif saved in self.capes and self._allowed(player, self.capes[saved]):
            self.engine.choose(who, self.capes[saved].pixels)
        else:
            self.engine.choose(who, None, restore=True)

    def _enqueue(self, who, viewer):
        key = (who, viewer)
        self._pending[key] = None
        # Coalesce updates: an existing pair sends only the latest choice.
        self._pending.move_to_end(key)
        while len(self._pending) > self.settings["max_pending_pairs"]:
            self._pending.popitem(last=False)
            with self.engine.lock:
                self.engine.stats["queue_evictions"] += 1

    def _queue_subject(self, who, online=None):
        online = self._online() if online is None else online
        if who in online:
            for viewer in online:
                self._enqueue(who, viewer)

    def _schedule_bootstrap(self, who, delay):
        # Store only UUID strings in delayed callbacks, not live player handles.
        def later():
            if self._running:
                self._bootstrap(who)
        self.server.scheduler.run_task(self, later, delay=delay)

    def _bootstrap(self, who):
        online = self._online()
        if who not in online or not self._protocol_ok:
            return
        if self.engine.has_choice(who):
            self._queue_subject(who, online)
        for subject in self.engine.active_ids():
            if subject in online:
                self._enqueue(subject, who)

    @event_handler(priority=EventPriority.HIGHEST, ignore_cancelled=True)
    def on_packet_send(self, event: PacketSendEvent):
        if self._ready and event.packet_id == MODAL_FORM_REQUEST:
            # Observe only. Never edit/cancel another plugin's UI packet. No
            # game sends, logging or task creation from this possibly async hook.
            native_forms = self.native_forms
            if native_forms is not None and event.player is not None:
                native_forms.form_handoff.observe(str(event.player.unique_id), bytes(event.payload))
            return
        if not self._ready or not self._protocol_ok or event.packet_id not in (PLAYER_LIST, PLAYER_SKIN):
            return
        try:
            original = bytes(event.payload)
            replacement = self.engine.observe(event.packet_id, original)
            if replacement != original:
                event.payload = replacement
        except Exception as exc:
            # Avoid game API access or logging from a potentially asynchronous event.
            # The next main-thread tick logs the fault once. Do not cancel the packet.
            with self.engine.lock:
                self.engine.fault = "Unexpected packet error; writes stopped: " + type(exc).__name__
                self.engine.errors.append(type(exc).__name__)

    @event_handler
    def on_player_join(self, event: PlayerJoinEvent):
        if not self._ready:
            return
        player = event.player
        try:
            self.manager.remember(self._identity(player), player.name)
        except (OSError, ValueError) as exc:
            self.logger.error("Could not update cape player directory: " + str(exc))
        self._load_saved(player)
        who = self._who(player)
        self._schedule_bootstrap(who, 20)
        self._schedule_bootstrap(who, 80)
        # No automatic join advertisement, even for legacy join_hint=true.
        # Approval/rejection inbox delivery and appearance restoration are separate.

    @event_handler
    def on_player_quit(self, event: PlayerQuitEvent):
        if not self._ready:
            return
        who = self._who(event.player)
        self.manager.progress.forget(self._identity(event.player))
        self.wardrobe.invalidate(event.player)
        if self.studio:
            self.studio.forget(who)
        if self.native_forms:
            self.native_forms.invalidate(event.player)
        self.engine.drop(who)
        with self.engine.lock:
            self._listed_for.pop(who, None)
            for listed in self._listed_for.values():
                listed.discard(who)
        for task in self._asset_refresh_tasks.pop(who, ()):
            task.cancel()
        self._cooldowns.pop(who, None)
        for pair in tuple(self._pending):
            if who in pair:
                self._pending.pop(pair, None)

    @event_handler
    def on_player_respawn(self, event: PlayerRespawnEvent):
        if self._ready:
            self.wardrobe.invalidate(event.player)
            if self.native_forms:
                self.native_forms.invalidate(event.player)
            self._schedule_bootstrap(self._who(event.player), 20)

    def _schedule_asset_refreshes(self, who):
        # Coalesce dressing-room/selector activity. At most three delayed tasks
        # are retained per subject, never one unbounded chain per skin change.
        for task in self._asset_refresh_tasks.pop(who, ()):
            task.cancel()
        delays = self.settings["asset_refresh_delays_ticks"]
        if not delays or not self.engine.has_choice(who):
            return
        jobs = []
        self._asset_refresh_tasks[who] = jobs
        remaining = len(delays)
        def later():
            nonlocal remaining
            try:
                if (self._asset_refresh_tasks.get(who) is not jobs or not self._running or
                        not self._protocol_ok or self.engine.paused or self.engine.fault or
                        not self.engine.has_choice(who)):
                    return
                record = self.engine.capture_for(who)
                if record and (record.skin.persona or record.skin.premium):
                    self._queue_subject(who)
            finally:
                remaining -= 1
                if remaining == 0 and self._asset_refresh_tasks.get(who) is jobs:
                    self._asset_refresh_tasks.pop(who, None)
        for delay in delays:
            jobs.append(self.server.scheduler.run_task(self, later, delay=delay))

    @event_handler(priority=EventPriority.HIGHEST, ignore_cancelled=True)
    def on_player_skin_change(self, event: PlayerSkinChangeEvent):
        if self._ready and self._protocol_ok:
            self.wardrobe.invalidate(event.player)
            # Outgoing packets, not event.new_skin's reduced wrapper, supply our originals.
            self._schedule_asset_refreshes(self._who(event.player))

    @event_handler(priority=EventPriority.MONITOR, ignore_cancelled=True)
    def on_list_visibility(self, event: PacketSendEvent):
        # Endstone has no Player.can_see. Use only player-list
        # membership actually sent to this recipient. No extra server calls.
        if (not self._ready or not self._protocol_ok or self.engine.fault
                or event.packet_id != PLAYER_LIST or getattr(event, "is_cancelled", False)):
            return
        viewer = None
        try:
            if event.player is not None:
                viewer = self._who(event.player)
            packet = parse_list_packet(bytes(event.payload), protocol=self._codec_protocol)
            limit = self.settings["max_cached_players"]
            with self.engine.lock:
                if viewer is None:
                    # No recipient means no evidence for a new cross-player send.
                    for entry in packet.entries:
                        if not entry.is_add:
                            for listed in self._listed_for.values():
                                listed.discard(entry.uuid)
                    return
                members = self._listed_for.setdefault(viewer, set())
                self._listed_for.move_to_end(viewer)
                for entry in packet.entries:
                    if entry.is_add:
                        if len(members) < limit:
                            members.add(entry.uuid)
                    else:
                        members.discard(entry.uuid)
                while len(self._listed_for) > limit:
                    self._listed_for.popitem(last=False)
        except Exception:
            # If an outgoing transition cannot be read, forget the affected
            # audience. The normal packet observer owns the write safety stop.
            with self.engine.lock:
                if viewer is None:
                    self._listed_for.clear()
                else:
                    self._listed_for.pop(viewer, None)
                self.engine.stats["visibility_resets"] += 1

    def _viewer_knows(self, viewer, subject, viewer_id, who):
        check = getattr(viewer, "can_see", None)
        if callable(check):
            return bool(check(subject))
        with self.engine.lock:
            return who in self._listed_for.get(viewer_id, ())

    def _send_pair(self, who, viewer_id, online, *, original=False):
        subject, viewer = online.get(who), online.get(viewer_id)
        if not subject or not viewer:
            return
        # Updating a player-list entry must never reveal a vanished player.
        if who != viewer_id and not self._viewer_knows(viewer, subject, viewer_id, who):
            with self.engine.lock:
                self.engine.stats["hidden_viewers_skipped"] += 1
            return
        packets = self.engine.packet_set(who, original=original)
        mode = self.settings["self_update_mode"]
        record = self.engine.capture_for(who)
        asset_self = bool(who == viewer_id and record and
                          (record.skin.persona or record.skin.premium) and
                          self.engine.options_for(who).repair_asset_capes)
        if asset_self and mode == "player_list_then_skin" and any(pid == PLAYER_LIST for pid, _ in packets):
            # An immediate skin packet can compete with the local asset resolver.
            # Keep the self update on the player-list path; viewers still receive
            # their own full updates and all fields needed to resolve the outfit.
            mode = "player_list"
        for packet_id, payload in packets:
            if who == viewer_id:
                if mode == "player_list" and packet_id != PLAYER_LIST:
                    continue
                if mode == "skin_only" and packet_id != PLAYER_SKIN:
                    continue
            self.engine.note_own_send(packet_id, payload)
            viewer.send_packet(packet_id, payload)
            with self.engine.lock:
                self.engine.stats[f"sent_{packet_id}"] += 1
                if asset_self and packet_id == PLAYER_LIST:
                    self.engine.stats["asset_self_list_updates"] += 1

    def _sync_management(self, force=False):
        # Main-thread only. Worker threads touch management files, never Endstone.
        self._access_ticks += 1
        revision = self.manager.version()
        changed = revision != self._management_revision
        if not changed and not force and self._access_ticks < 50:
            return
        self._access_ticks = 0
        if changed:
            self.capes = self.manager.wearables()
            self._management_revision = revision
            if self.publisher:
                self.publisher.request()
        for player in self.server.online_players:
            who = self._who(player)
            selected = self.preferences.get(self._identity(player))
            cape = self.capes.get(selected)
            active = player.has_permission("oni_capes.use") and (selected == "none" or bool(cape and self._allowed(player, cape)))
            desired = cape.pixels if active and cape else None
            with self.engine.lock:
                had = who in self.engine.choices
                previous = self.engine.choices.get(who)
            if active != had or (active and previous != desired):
                self.engine.choose(who, desired, restore=not active)

    def _tick(self):
        if self._running:
            self._sync_management()
            if self.studio:
                self.studio.tick()
            self._workflow_tick()
            if self.native_forms:
                self.native_forms.tick()
        if not self._running or not self._protocol_ok:
            return
        if self.engine.fault:
            if self.engine.fault != self._last_fault:
                self.logger.error(self.engine.fault + " Run capesadmin report; native packets are left unchanged.")
                self._last_fault = self.engine.fault
            self._pending.clear()
            return
        # Idle ticks do not resend skins or enumerate players.
        dirty = self.engine.drain_dirty()
        if not dirty and not self._pending:
            return
        online = self._online()
        for who in dirty:
            self._queue_subject(who, online)
            record = self.engine.capture_for(who)
            if record and (record.skin.persona or record.skin.premium):
                self._schedule_asset_refreshes(who)
        for _ in range(self.settings["send_recipients_per_tick"]):
            if not self._pending:
                break
            (who, viewer), _ = self._pending.popitem(last=False)
            try:
                self._send_pair(who, viewer, online)
            except Exception as exc:
                with self.engine.lock:
                    self.engine.stats["send_errors"] += 1
                    self.engine.fault = "Packet send failed; writes stopped: " + type(exc).__name__
                    self.engine.errors.append(type(exc).__name__)
                self._pending.clear()
                break

    def _current_label(self, player):
        saved = self.preferences.get(self._identity(player))
        if saved == "none":
            return "Cape hidden"
        if saved in self.capes:
            return self.capes[saved].name
        return "Original cape"

    def _select(self, player, selected, *, bypass_cooldown=False):
        # Recheck current management state for command and form selections alike.
        self._sync_management()
        problem = selection_blocker(self, player, selected)
        if problem:
            self._tell(player, str(problem))
            return False
        who = self._who(player)
        now = time.monotonic()
        wait = self._cooldowns.get(who, 0) - now
        if wait > 0 and not bypass_cooldown and selected is not None:
            self._tell(player, f"Please wait {math.ceil(wait)} seconds before changing capes again.")
            return False
        try:
            self.preferences.set(self._identity(player), selected)
        except (OSError, ValueError) as exc:
            self.logger.error("Could not save cape selection: " + type(exc).__name__)
            self._tell(player, "Selection was not changed because it could not be saved.")
            return False
        self.engine.choose(who, self.capes[selected].pixels if selected not in (None, "none") else None,
                           restore=selected is None)
        self._cooldowns[who] = now + self.settings["selection_cooldown_seconds"]
        record = self.engine.capture_for(who)
        label = self._current_label(player)
        if selected is not None and record and (record.skin.persona or record.skin.premium):
            self._schedule_asset_refreshes(who)
        if record is None:
            self._tell(player, f"Saved: {label}. Waiting for your original appearance. "
                       "Reconnect or change your skin, then check /capes status.")
        elif selected is not None and record.skin.persona and not self.settings["allow_persona_skins"]:
            self._tell(player, f"Saved: {label}. Character Creator overrides are disabled. "
                       "Ask an admin to enable allow_persona_skins, or restore your original cape.")
        else:
            self._tell(player, f"Saved: {label}. Appearance update queued. Check in third person and with another player.")
        return True

    def _random(self, player):
        allowed = [cape.id for cape in self.capes.values() if self._allowed(player, cape)]
        if allowed:
            self._select(player, random.choice(allowed))
        else:
            self._tell(player, "No capes are available to you.")

    def _menu(self, player, query="", *, landing="home"):
        """The wardrobe has no server-form or Marketplace fallback."""
        if not player.has_permission("oni_capes.use"):
            self._tell(player, "You do not have permission to use capes.")
            return
        try:
            if not self.wardrobe.open(player, query, landing=landing):
                self._tell(player, "Custom wardrobe unavailable on this client. Use /capes list or /capes set <id>.")
        except ValueError as exc:
            self._tell(player, str(exc))

    def _player_status(self, player):
        record = self.engine.capture_for(self._who(player))
        mode = "unknown" if not record else record.skin.kind
        self._tell(player, f"Selected: {self._current_label(player)} | Skin: {mode}")
        self._tell(player, f"Original cached: {bool(record)} | Self/list template: {bool(record and record.entry)} | "
                   f"Protocol: {self._protocol}/{PROTOCOL}")
        self._tell(player, f"Paused: {self.engine.paused} | Fault: {self.engine.fault or 'none'} | "
                   f"Self mode: {self.settings['self_update_mode']}")
        self._tell(player, f"Compatibility: {self.engine.modes.get(self._who(player), 'auto')} | "
                   f"Character Creator enabled: {self.settings['allow_persona_skins']}")
        if record:
            from .asset_skin import summary as asset_summary
            detail = asset_summary(record.skin, self.engine.options_for(self._who(player)))
            self._tell(player, f"Native raster: {record.skin.width}x{record.skin.height} | "
                       f"Asset ID retained: {detail['asset_id_preserved']}")
            self._tell(player, f"Asset cape repair: {detail['repair_enabled']} | "
                       f"Cape binding added: {detail['cape_binding_added']} | "
                       f"Existing cape piece: {detail['cape_piece_policy']} | "
                       f"Self-contained cache refresh: {detail['self_contained_cache_refresh']}")
            if detail['client_asset_resolution']:
                self._tell(player, "This appearance has no baked skin pixels; the client must resolve its "
                           "Character Creator/Marketplace assets. The plugin does not substitute a classic skin.")
        self._tell(player, "These are server diagnostics, not a confirmation that your client rendered the cape.")

    def _set_compatibility(self, player, mode):
        if not player.has_permission("oni_capes.use"):
            self._tell(player, "You do not have permission to use capes.")
            return
        if mode not in ("auto", "cape_only", "refresh", "preserve"):
            self._tell(player, "Use /capes compat auto, cape_only, refresh or preserve.")
            return
        if not self._protocol_ok or self.engine.fault:
            self._tell(player, "Appearance updates are disabled; export /capesadmin report first.")
            return
        who = self._who(player)
        now = time.monotonic()
        if self._cooldowns.get(who, 0) > now:
            self._tell(player, "Please wait before changing your compatibility mode.")
            return
        try:
            self.compatibility.set(self._identity(player), None if mode == "auto" else mode)
        except (OSError, ValueError) as exc:
            self._tell(player, "Mode not changed because it could not be saved: " + type(exc).__name__)
            return
        self.engine.set_mode(who, mode)
        self._cooldowns[who] = now + self.settings["selection_cooldown_seconds"]
        self._schedule_asset_refreshes(who)
        self._tell(player, f"Compatibility saved: {mode}. Your native body/model is not converted. "
                   "Use /capes original to undo the cape override.")

    def _compatibility_menu(self, player):
        owner = self._who(player)
        modes = ("auto", "cape_only", "refresh", "preserve")
        def submit(current, index):
            if not self._running or self._who(current) != owner or type(index) is not int:
                return
            if 0 <= index < len(modes):
                self._set_compatibility(current, modes[index])
        self._show_form(player, ActionForm(
            title="Cape Skin Compatibility",
            content=("Auto keeps your outfit and required asset lookup keys, adds a missing cape attachment, and replaces only "
                     "the existing cape accessory. Body geometry, pixels and outfit colors are preserved.\n"
                     "Cape-only also removes an existing cape accessory. Alternate refresh changes the "
                     "network skin cache ID and is experimental. Preserve uses the earlier minimal override.\n"
                     "No mode converts your body to a classic skin. /capes original restores the native appearance."),
            buttons=[Button(text="Auto / repair cape attachment"), Button(text="Cape-only / replace cape accessory"),
                     Button(text="Alternate cache refresh / experimental"),
                     Button(text="Preserve / legacy minimal override")], on_submit=submit))

    def _admin_status(self, sender):
        status = self.engine.status()
        self._tell(sender, f"OniCapes {__version__} | BDS {self.server.minecraft_version} | "
                   f"Protocol {self._protocol}/{PROTOCOL} | Gate: {self._protocol_ok}")
        self._tell(sender, f"Capes: {len(self.capes)} | Cached players: {status['cached_players']} | "
                   f"Selected: {status['selected_players']} | Cache: {status['cache_bytes']:,} bytes | "
                   f"Queued pairs: {len(self._pending)}")
        self._tell(sender, f"Paused: {status['paused']} | Fault: {status['fault'] or 'none'}")
        self._tell(sender, f"Packet counters: {status['counters']}")

    def _report(self, sender):
        report = {
            "plugin": "Oni Capes", "version": __version__, "build_type": "release",
            "utc": datetime.now(timezone.utc).isoformat(),
            "minecraft_version": str(self.server.minecraft_version),
            "endstone_version": str(getattr(self.server, "version", "unknown")),
            "server_protocol": self._protocol, "required_protocol": PROTOCOL, "selected_codec": getattr(self, "_codec_protocol", None),
            "experimental_2225": getattr(self, "_codec_protocol", None) == 2225, "runtime_compatibility": runtime_info(self.server, selected_codec=getattr(self, "_codec_protocol", None)),
            "protocol_gate": self._protocol_ok, "startup_error": self._startup_error,
            "ready": self._ready,
            "privacy": "No player identifiers, skin bytes, packet payloads, tokens or addresses included.",
            "live_rendering_validated": False,
        }
        if self._ready:
            report['menus'] = {'wardrobe_presenter_bound': self.wardrobe.bound,
                               'stock_client_custom_wardrobe': bool(self.studio),
                               'wardrobe_renderer': 'private_3d' if self.studio else 'unavailable',
                               'camera_ready': self.studio is not None and self.studio.preset is not None,
                               'active_wardrobes': len(self.studio.rooms) if self.studio else 0,
                               'images_require_texture_pack': False,
                               'pending_transitions': len(self.native_forms.jobs) if self.native_forms else 0,
                               'tested_client': 'Minecraft for Windows 26.71'}
            report.update(settings=dict(self.settings), engine=self.engine.status(),
                          queued_pairs=len(self._pending), cape_count=len(self.capes))
        path = self.root / "diagnostics.json"
        try:
            atomic_json(path, report)
            self._tell(sender, "Report saved: " + str(path.resolve()))
        except (OSError, ValueError) as exc:
            self._tell(sender, "Could not write diagnostic report: " + type(exc).__name__)

    def _reload(self, sender):
        try:
            settings = load_settings(self.root)
            preferences = Preferences(self.root / "players.json")
            compatibility = Preferences(self.root / "compatibility.json")
            self.manager.reload()
            capes = self.manager.wearables()
        except (OSError, ValueError) as exc:
            self._tell(sender, f"Reload refused. Existing settings retained: {exc}")
            return
        previous = set(self.engine.active_ids())
        self.settings, self.capes, self.preferences = settings, capes, preferences
        self.compatibility = compatibility
        self.engine.configure(patch_options(settings), settings["max_cached_players"],
                              settings["max_cache_mebibytes"] * 1024 * 1024)
        self.engine.paused = not settings["enabled"]
        online = self._online()
        for player in online.values():
            self._load_saved(player)
        for who in previous | set(self.engine.active_ids()):
            self._queue_subject(who, online)
        self._tell(sender, f"Reloaded {len(capes)} capes. A packet fault stays stopped until /capesadmin retry.")

    def _find_player(self, name):
        folded = name.casefold()
        return next((p for p in self.server.online_players if p.name.casefold() == folded), None)

    def on_command(self, sender: CommandSender, command: Command, args: list[str]) -> bool:
        is_admin = command.name.lower() == "capesadmin"
        permission = "oni_capes.admin" if is_admin else "oni_capes.use"
        if not sender.has_permission(permission):
            self._tell(sender, "You do not have permission to use this command.")
            return True
        try:
            parts = shlex.split(" ".join(args))
        except ValueError:
            self._tell(sender, "Unclosed quotation mark in command.")
            return True
        verb = parts[0].lower() if parts else ""
        if is_admin and verb == "report":
            self._report(sender)
            return True
        if not self._ready:
            self._tell(sender, "Plugin startup stopped: " + self._startup_error)
            return True
        if is_admin:
            if isinstance(sender, Player) and verb not in ("status", "report"):
                self.wardrobe.invalidate(sender)
                if self.native_forms:
                    self.native_forms.invalidate(sender)
            if self._management_command(sender, parts):
                return True
            if verb in ("", "status"):
                self._admin_status(sender)
            elif verb == "reload":
                self._reload(sender)
            elif verb == "off":
                self.engine.paused = True
                for who in self.engine.active_ids():
                    self._queue_subject(who)
                self._tell(sender, "Paused for this session; original appearances queued. Saved choices retained. "
                           "Set enabled=false in config.json for a persistent pause.")
            elif verb in ("on", "retry"):
                if not self._protocol_ok:
                    self._tell(sender, "Cannot bypass the protocol safety gate.")
                elif verb == "on" and self.engine.fault:
                    self._tell(sender, "Export /capesadmin report first. Then use /capesadmin retry to clear the fault.")
                else:
                    if verb == "retry":
                        self.engine.reset_fault()
                        self._last_fault = ""
                    self.engine.paused = False
                    for who in self.engine.active_ids():
                        self._queue_subject(who)
                    self._tell(sender, "Appearance overrides enabled for this session. Check two clients.")
            elif verb == "refresh":
                if len(parts) > 1:
                    target = self._find_player(" ".join(parts[1:]))
                    if not target:
                        self._tell(sender, "No online player with that exact name.")
                        return True
                    self._queue_subject(self._who(target))
                else:
                    for who in self.engine.active_ids():
                        self._queue_subject(who)
                self._tell(sender, "Appearance refresh queued for cached players.")
            elif verb == "set" and len(parts) >= 3:
                target = self._find_player(" ".join(parts[2:]))
                if not target:
                    self._tell(sender, "No online player with that exact name.")
                else:
                    value = None if parts[1].lower() == "original" else parts[1].lower()
                    success = self._select(target, value, bypass_cooldown=True)
                    self._tell(sender, "Selection saved for " + target.name if success else "Selection was not changed.")
            else:
                self._tell(sender, "Admin: status | report | reload | off | on | retry | refresh [player] | "
                           "set <cape_id|none|original> <player>")
            return True
        if not isinstance(sender, Player):
            self._tell(sender, "Use /capes in game, or capesadmin from the console.")
            return True
        if getattr(self, 'studio', None) and self.studio.control(sender, verb, parts[1:]):
            return True
        diagnostic = verb == "status" or (verb == "wardrobe" and len(parts) > 1 and parts[1].lower() in ("status", "check"))
        if not diagnostic:
            if self.native_forms:
                self.native_forms.invalidate(sender)
            self.wardrobe.invalidate(sender)
        if verb == "wardrobe" and diagnostic:
            state = "registered" if self.wardrobe.bound else "unavailable"
            camera = "ready" if self.studio and self.studio.preset is not None else "waiting"
            device = self.studio.controls(sender) if self.studio else "unknown"
            self._tell(sender, f"Oni {__version__} | 3D wardrobe {state} | Camera {camera} | {device}")
            self._player_status(sender)
        elif verb in ("", "wardrobe", "menu", "catalog", "catalogue", "category"):
            landing = {'catalog': 'gallery', 'catalogue': 'gallery', 'category': 'groups'}.get(verb, 'home')
            self._menu(sender, landing=landing)
        elif verb in ("submit", "designs"):
            self._submission_code(sender)
        elif verb == "progress":
            self._menu(sender, landing="progress")
        elif verb == "inbox":
            self._inbox(sender)
        elif verb == "search":
            self._menu(sender, query=" ".join(parts[1:]), landing="search")
        elif verb == "status":
            self._player_status(sender)
        elif verb in ("compat", "compatibility"):
            if len(parts) == 2:
                self._set_compatibility(sender, parts[1].lower())
            else:
                self._compatibility_menu(sender)
        elif verb == "refresh":
            saved = self.preferences.get(self._identity(sender))
            self._select(sender, saved)
        elif verb in ("original", "reset", "off"):
            self._select(sender, None)
        elif verb in ("none", "hide"):
            self._select(sender, "none")
        elif verb == "random":
            self._random(sender)
        elif verb == "list":
            self._tell(sender, ", ".join(c.id for c in self.capes.values() if self._allowed(sender, c)))
        elif verb == "set" and len(parts) == 2:
            self._select(sender, parts[1].lower())
        elif verb in self.capes:
            self._select(sender, verb)
        else:
            self._tell(sender, "Use /capes, /capes <cape_id>, /capes original, /capes none, /capes random, "
                       "/capes refresh, /capes compat or /capes status.")
        return True

    def on_disable(self):
        self.wardrobe.stop()
        if self.native_forms:
            self.native_forms.stop()
        self._running = False
        if self.publisher:
            self.publisher.stop()
        if self._backend is not None:
            self._backend.stop()
            self._backend = None
        for tasks in self._asset_refresh_tasks.values():
            for task in tasks:
                task.cancel()
        self._asset_refresh_tasks.clear()
        if self._tick_task:
            self._tick_task.cancel()
        if not self._ready:
            return
        try:
            self.manager.progress.flush(force=True)
        except (ValueError, OSError) as exc:
            self.logger.error("Could not save progress during shutdown: " + str(exc))
        # Best effort during shutdown; restoring is not attempted after a codec fault.
        self.engine.paused = True
        if self._protocol_ok and not self.engine.fault:
            online = self._online()
            for who in self.engine.active_ids():
                for viewer in online:
                    try:
                        self._send_pair(who, viewer, online, original=True)
                    except Exception:
                        pass
        self._ready = False
        self._pending.clear()
        for who in tuple(self.engine.records):
            self.engine.drop(who)


    def _submission_code(self, player):
        self._menu(player, landing="designs")

    def record_event(self, player, event):
        """Increment active goals for a verified game event on the server thread."""
        if not self._can_earn(player):
            return False
        self.manager.progress.action(self._identity(player), "event:" + valid_id(event))
        return True

    def award_goal(self, player, track, goal):
        """Server-thread event bridge. Goals are numbered 1 through 3."""
        if not self._running or not player.has_permission("oni_capes.use"):
            return False
        if type(goal) is not int or goal not in (1, 2, 3) or track == "contest":
            raise ValueError("Expected an event track and a goal numbered 1-3")
        return self.manager.act("progress_award", {"player": self._identity(player),
                                "track": track, "goal": goal}, actor="server:event")

    def _can_earn(self, player):
        return (self._running and self._protocol_ok and not self.engine.paused
                and not self.engine.fault and player.has_permission("oni_capes.use")
                and not (self.studio and self._who(player) in self.studio.rooms))

    @event_handler(priority=EventPriority.MONITOR, ignore_cancelled=True)
    def on_reward_break(self, event: BlockBreakEvent):
        if self._can_earn(event.player):
            self.manager.progress.action(self._identity(event.player),
                                         "break:" + event.block.type.removeprefix("minecraft:"))

    @event_handler(priority=EventPriority.MONITOR, ignore_cancelled=True)
    def on_reward_place(self, event: BlockPlaceEvent):
        if self._can_earn(event.player):
            self.manager.progress.action(self._identity(event.player),
                                         "place:" + event.block_placed_state.type.removeprefix("minecraft:"))

    def _sample_progress(self, player):
        who = self._identity(player)
        progress = self.manager.progress
        if not self._can_earn(player):
            progress.forget(who)
            return
        loc = player.location
        position = (player.dimension.type.value, loc.x, loc.z, loc.y)
        grounded = player.is_on_ground
        ice = False
        if grounded and any(row[1] == "ice" for key in progress.active() for row in progress.objectives(key)):
            block = player.dimension.get_block_at(math.floor(loc.x), math.floor(loc.y-.1), math.floor(loc.z))
            ice = block.type in ("minecraft:ice", "minecraft:blue_ice", "minecraft:packed_ice", "minecraft:frosted_ice")
        progress.sample(who, position, grounded, ice)

    def _manage(self, sender, op, data):
        if not self._running or not sender.has_permission("oni_capes.admin"):
            self._tell(sender, "Admin permission is required.")
            return None
        actor = "game:" + self._identity(sender) if isinstance(sender, Player) else "console"
        try:
            result = self.manager.act(op, data, actor=actor)
            self._sync_management(force=True)
            self._tell(sender, "Saved: " + op + (" | " + str(result) if result else ""))
            return result
        except (OSError, ValueError, TypeError) as exc:
            self._tell(sender, "Change not confirmed: " + str(exc))
            return None

    def _management_command(self, sender, parts):
        verb = parts[0].lower() if parts else ""
        if verb in ("catalog", "catalogue", "panel") or (not verb and isinstance(sender, Player)):
            if isinstance(sender, Player):
                if verb in ("catalog", "catalogue"):
                    admin_ui.catalogue(self, sender)
                else:
                    admin_ui.home(self, sender)
            else:
                self._tell(sender, ", ".join(self.capes))
            return True
        recognized = {"progress", "access", "enable", "disable", "show", "hide", "grant", "revoke", "deny", "undeny",
                      "group", "groups", "import", "approve", "reject", "recover", "queue", "audit", "web", "pack", "staff", "base", "help"}
        if verb not in recognized:
            return False
        try:
            if verb == "progress":
                from .progression import EVENTS
                if len(parts) == 1 or parts[1] == "list":
                    self._tell(sender, "Active rewards: " + ", ".join(sorted(self.manager.progress.active())))
                    self._tell(sender, "All events: " + ", ".join(sorted(EVENTS)))
                elif parts[1] == "status" and len(parts) >= 3:
                    who = self.manager.resolve(" ".join(parts[2:]))
                    self._tell(sender, str(self.manager.progress.status(who)))
                elif parts[1] == "contest" and len(parts) >= 3:
                    self._manage(sender, "progress_award", {"track": "contest", "player": " ".join(parts[2:])})
                elif parts[1] == "complete" and len(parts) >= 4:
                    self._manage(sender, "progress_award", {"track": parts[2], "player": " ".join(parts[3:])})
                elif parts[1] == "goal" and len(parts) >= 5 and parts[3] in ("1", "2", "3"):
                    self._manage(sender, "progress_award", {"track": parts[2], "goal": int(parts[3]),
                                                         "player": " ".join(parts[4:])})
                else:
                    raise ValueError("progress list | status <player> | contest <player> | goal <track> <1-3> <player> | complete <track> <player>")
            elif verb == "base":
                if not sender.has_permission("oni_capes.admin"):
                    raise ValueError("Admin permission is required")
                action = parts[1].lower() if len(parts) > 1 else "status"
                if action == "status":
                    self._tell(sender, str(base_summary(self.manager, " ".join(parts[2:]) if len(parts) > 2 else None)))
                    self._tell(sender, "Players have base access by default. Custom capes are separate. Disabled capes and explicit blocks still win.")
                elif action in ("grant", "revoke") and len(parts) >= 3:
                    self._manage(sender, "group_add" if action == "grant" else "group_remove",
                                 {"group": BASE_GROUP, "player": " ".join(parts[2:])})
                    if action == "revoke":
                        self._tell(sender, "Removing base membership does not remove individual cape grants or other allowed routes.")
                else:
                    raise ValueError("base grant/revoke <player> | base status [player]")
            elif verb == "access" and len(parts) == 3:
                changes = {"access": parts[2]}
                if parts[2] == "public":
                    changes.update(permission="", groups=[])
                self._manage(sender, "cape_update", {"id": parts[1], "changes": changes})
            elif verb in ("enable", "disable", "show", "hide") and len(parts) == 2:
                key = "enabled" if verb in ("enable", "disable") else "visible"
                self._manage(sender, "cape_update", {"id": parts[1], "changes": {key: verb in ("enable", "show")}})
            elif verb in ("grant", "revoke", "deny", "undeny") and len(parts) >= 3:
                self._manage(sender, verb, {"cape": parts[1], "player": " ".join(parts[2:])})
            elif verb == "groups" and len(parts) == 3:
                groups = [] if parts[2] == "none" else parts[2].split(",")
                self._manage(sender, "cape_update", {"id": parts[1], "changes": {"access": "restricted", "groups": groups}})
            elif verb == "group" and len(parts) >= 3:
                action, gid = parts[1], parts[2]
                if action == "create":
                    self._manage(sender, "group_create", {"group": gid, "name": " ".join(parts[3:]) or gid})
                elif action in ("add", "remove") and len(parts) >= 4:
                    self._manage(sender, "group_" + action, {"group": gid, "player": " ".join(parts[3:])})
                else:
                    raise ValueError("group create <id> [name] | group add/remove <id> <player>")
            elif verb == "import" and len(parts) >= 2:
                self._manage(sender, "import", {"filename": parts[1], "metadata": {"name": " ".join(parts[2:]) or parts[1][:-4]}})
            elif verb == "approve" and len(parts) == 2:
                self._manage(sender, "approve", {"submission": parts[1]})
            elif verb == "approve" and 3 <= len(parts) <= 5:
                if len(parts) == 5 and parts[4] not in ("author", "noauthor"):
                    raise ValueError("approval author option must be author or noauthor")
                self._manage(sender, "approve", {"submission": parts[1], "id": parts[2],
                    "access": parts[3] if len(parts) >= 4 else "restricted", **({"grant_author": parts[4] == "author"} if len(parts) == 5 else {})})
            elif verb == "recover" and len(parts) == 2:
                self._manage(sender, "recover_publication", {"submission": parts[1]})
            elif verb == "reject" and len(parts) >= 3:
                self._manage(sender, "reject", {"submission": parts[1], "note": " ".join(parts[2:])})
            elif verb == "queue":
                if isinstance(sender, Player):
                    admin_ui.submissions(self, sender)
                else:
                    pending = [(sid, sub["name"]) for sid, sub in self.manager.snapshot(True)["submissions"].items() if sub["status"] == "pending"]
                    self._tell(sender, str(pending))
            elif verb == "audit":
                for entry in self.manager.snapshot(True)["audit"][-5:]:
                    self._tell(sender, str(entry))
            elif verb == "pack":
                if not self.publisher:
                    raise ValueError("Legacy pack cleanup status unavailable; check the console.")
                action = parts[1].lower() if len(parts) > 1 else "status"
                if action == "cleanup":
                    self.publisher.cleanup()
                elif action == "sync" and isinstance(self.publisher, CapeImages):
                    self.publisher.sync_now()
                elif action != "status":
                    raise ValueError("Use capesadmin pack status, sync or cleanup (legacy UI only).")
                self._tell(sender, "TK Cape Images publishes artwork only. Restart and reconnect after publication.")
                self._tell(sender, str(self.publisher.snapshot()))
            elif verb == "web":
                action = parts[1] if len(parts) == 2 else "status"
                if action == "start":
                    if self._backend:
                        self._tell(sender, "Backend is already running.")
                    else:
                        self._backend = Backend(self.root, self.manager, auth=self.staff, publisher=self.publisher)
                        self._tell(sender, "Creator and staff-login service started. Autostart is controlled by backend.json enabled.")
                elif action == "stop":
                    if self._backend:
                        self._backend.stop(); self._backend = None
                    self._tell(sender, "Backend stopped for this session.")
                elif action != "status":
                    raise ValueError("web start | stop | status")
                self._tell(sender, "Backend running: " + str(bool(self._backend)) + "; configuration: backend.json; staff login: /admin; initial credentials: admin-login.txt (private). Set HTTPS public_origin for players.")
            else:
                self._tell(sender, "Catalogue: /capesadmin catalog | access <cape> public/restricted | enable/disable/show/hide <cape>")
                self._tell(sender, "Base collection (included by default): base grant/revoke <player> | base status [player]. Custom capes stay separate.")
                self._tell(sender, "Access: grant/revoke/deny/undeny <cape> <player> | group create/add/remove ... | groups <cape> <group1,group2|none>")
                self._tell(sender, "Imports: import <filename.png> [name] | queue | approve <submission> <id> [public/restricted] [author/noauthor] | reject <submission> <reason>")
                self._tell(sender, "Backend: web start/stop/status | audit | reload | report. Revoke removes a direct grant; deny blocks public/group/permission access too.")
        except (OSError, ValueError, TypeError) as exc:
            self._tell(sender, "Management command failed: " + str(exc))
        return True


    def _show_form(self, player, form):
        """One native screen per action; transitions yield to another plugin."""
        if self.native_forms:
            self.native_forms.send(player, form)
        else:
            player.send_form(form)

    def _cape_icon(self, ident):
        image = self._cape_images(ident)
        return image["icon"][:-4] if image.get("ready") else None

    def _cape_images(self, ident):
        if isinstance(self.publisher, CapeImages):
            return self.publisher.describe(self.capes.get(ident))
        return {"ready": False, "message": "Cape images unavailable; staff should inspect capesadmin pack status."}

    def _inbox(self, player):
        messages = self.manager.notices(self._identity(player), include_delivered=True)[-20:]
        if not messages:
            self._tell(player, "No cape review messages yet.")
        for nid, note in messages:
            self._tell(player, note["message"])
        self._notice_ack_queue.setdefault(self._identity(player), set()).update(n for n,v in messages)

    def _workflow_tick(self):
        # A bounded once-per-second main-thread bridge handles chat. Publisher and
        # HTTP threads never call send_message, forms, or any other Endstone API.
        self._workflow_ticks += 1
        if self._workflow_ticks < 10:
            return
        self._workflow_ticks = 0
        if self.publisher:
            status = self.publisher.snapshot()
            label = str((status["state"], status.get("version"), status.get("error")))
            if label != self._last_publisher_state:
                self._last_publisher_state = label
                message = "TK cape artwork pack: " + label
                (self.logger.warning if status["state"] in ("error", "needs_attention") else self.logger.info)(message)
        with self.manager.lock:
            pending = {sid for sid,s in self.manager.state["submissions"].items() if s["status"] == "pending"}
        try:
            self.manager.progress.flush()
        except (OSError, ValueError) as exc:
            self.logger.error("Progress checkpoint failed. Retrying in one minute. " + str(exc))
        active_staff = set()
        for player in self.server.online_players:
            try:
                if self.manager.progress.config['enabled']:
                    self._sample_progress(player)
            except (ValueError, RuntimeError, AttributeError) as exc:
                self.logger.warning("Cape progress sample skipped: " + str(exc))
            who = self._identity(player)
            acknowledged = self._notice_ack_queue.setdefault(who, set())
            for nid,note in self.manager.notices(who)[:5]:
                if nid not in acknowledged:
                    try:
                        self._tell(player, note["message"])
                        acknowledged.add(nid)
                    except Exception:
                        break
            if acknowledged:
                try:
                    self.manager.acknowledge(who, acknowledged)
                    acknowledged.clear()
                except (OSError, ValueError) as exc:
                    # Retain IDs in memory and retry without repeated chat messages.
                    self.logger.warning("Cape notice acknowledgement will be retried: " + type(exc).__name__)
            if player.has_permission("oni_capes.admin"):
                active_staff.add(who)
                if pending - self._staff_pending_seen.get(who, set()):
                    self._tell(player, f"{len(pending)} cape submission(s) await staff review. Open /admin on the cape website or /capesadmin queue.")
                self._staff_pending_seen[who] = pending.copy()
        self._staff_pending_seen = {k:v for k,v in self._staff_pending_seen.items() if k in active_staff}
        # Keep undelivered ack retries across disconnects, but no empty per-player map.
        self._notice_ack_queue = {k:v for k,v in self._notice_ack_queue.items() if v}
