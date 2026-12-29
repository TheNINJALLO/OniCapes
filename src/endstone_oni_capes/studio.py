"""Private, packet-only wardrobe for Bedrock 2259. No blocks or actors are
created in the level. Endstone discovers the concrete event annotations below.
"""
from collections import deque
from dataclasses import dataclass, field
from math import floor
from secrets import randbits
from time import monotonic
from uuid import uuid4

from endstone import Player
from endstone.event import (
    ActorDamageEvent, BlockBreakEvent, BlockPlaceEvent, EventPriority,
    PacketReceiveEvent, PacketSendEvent, PlayerDeathEvent, PlayerDimensionChangeEvent,
    PlayerDropItemEvent, PlayerInteractActorEvent, PlayerInteractEvent, PlayerItemHeldEvent,
    PlayerTeleportEvent, event_handler,
)

from . import studio_art as art, studio_wire as wire
from .binary import Reader, varuint
from .navigation import normalize_query
from .protocol import PLAYER_LIST, PLAYER_SKIN, make_skin_packet
from .studio_menu import Menu, input_kind, platform
from .wardrobe import Catalogue
from .rewards_menu import RewardsMenu, show_link


@dataclass
class ViewState:
    locked: int = 0
    hidden: set = field(default_factory=set)
    camera: bool = False
    device: str = 'UNKNOWN'
    mode: int = 0
    own: tuple | None = None
    # Reuse twelve IDs during this connection to bound the client's map cache.
    map_id: int = field(default_factory=lambda: (1 << 47) | (randbits(42) << 4))

    @property
    def kind(self):
        return input_kind(self.device, self.mode)


@dataclass
class SearchSign:
    pos: tuple
    opened: bool = False
    reply: bytes | None = None
    started: float = field(default_factory=monotonic)


@dataclass
class Room:
    token: str
    catalogue: Catalogue
    index: int
    original_slot: int
    origin: tuple
    stage: tuple
    dimension: int
    view: ViewState
    preset: int
    actor: int = field(default_factory=lambda: (1 << 46) | randbits(46))
    model: object = field(default_factory=uuid4)
    actions: deque = field(default_factory=lambda: deque(maxlen=12))
    blocks: list = field(default_factory=list)
    hidden: set = field(default_factory=set)
    canvas: bytes | None = None
    angle: int = 20
    delay: int = 2
    abort: bool = False
    owns_camera: bool = False
    owns_lock: bool = False
    syncing: bool = False
    last_turn: float = -1
    menu: Menu = field(init=False)
    sign: SearchSign | None = None
    drawn_kind: str = ''
    other_hud: set = field(default_factory=set)

    def __post_init__(self):
        self.menu = Menu(self.catalogue)

    @property
    def selected(self):
        return self.catalogue.entries[self.index]

    def browse(self, entries, label=''):
        previous = self.selected.id
        self.catalogue = self.menu.show(entries, label)
        self.index = next((n for n, entry in enumerate(entries) if entry.id == previous), 0)

    def pick(self, slot):
        """Number keys select the visible cards. Scroll past either edge to page."""
        if not 0 <= slot < art.PAGE:
            return
        total = len(self.catalogue.entries)
        here = self.index % art.PAGE
        if here == 0 and slot == art.PAGE-1:
            self.index = (self.index - 1) % total
        elif here == art.PAGE-1 and slot == 0:
            self.index = (self.index + 1) % total
        else:
            target = self.index - here + slot
            if target < total:
                self.index = target
            elif target == self.index+1:
                self.index = 0


def _stage(player):
    """Find clear air in loaded columns near the viewer, away from their body."""
    dim = player.dimension
    kind = dim.type.value
    loc = player.location
    x, z = floor(loc.x), floor(loc.z)
    levels = {0: (220, 283, 306, 174), 1: (94, 74, 55, 111), 2: (209, 175, 237)}
    for y in levels.get(kind, ()):
        if abs(y-loc.y) < 8:
            continue
        # Check the viewing frustum as well as every block we will display.
        if all(dim.get_block_at(x+i, y+j, z+k).type == 'minecraft:air'
               for k in (1, 0, -1, -2, -3)
               for j in range(-2, 3) for i in range(-6, 6)):
            return (x, y, z)
    return None


class Studio:
    """Packet hooks only observe client state or enqueue bounded input.

    Opening, drawing, committing a choice and restoring the scene all run
    on the server thread. Rooms hold no live Endstone player handles.
    """
    def __init__(self, plugin):
        self.p = plugin
        self.rooms = {}
        self.views = {}
        self.preset = None
        self.unbind = plugin.wardrobe.bind(self.present, self.dismiss)

    def controls(self, player):
        state = self.views.get(self.p._who(player))
        device = platform(getattr(player, 'device_os', ''))
        return f"{device} / {input_kind(device, state.mode if state else 0)}"

    def _send(self, player, room, packet_id, payload):
        if packet_id in (PLAYER_LIST, PLAYER_SKIN):
            self.p.engine.note_own_send(packet_id, payload)
        # Endstone raises PacketSendEvent within the send. Do not mistake
        # our own camera, HUD or lock for a new instruction from the server.
        if packet_id in (196, 300, 308):
            room.view.own = (packet_id, payload)
        try:
            player.send_packet(packet_id, payload)
        finally:
            room.view.own = None

    @event_handler(priority=EventPriority.MONITOR, ignore_cancelled=True)
    def outgoing(self, event: PacketSendEvent):
        pid = event.packet_id
        if pid == 198:
            try:
                self.preset = wire.camera_presets(bytes(event.payload)).get('minecraft:free')
            except ValueError:
                self.preset = None
            return
        if pid not in (196, 300, 308, 46, 100) or event.player is None:
            return
        who = self.p._who(event.player)
        room = self.rooms.get(who)
        if pid in (46, 100):
            if room:
                room.abort = True
            return
        state = self.views.setdefault(who, ViewState())
        raw = bytes(event.payload)
        if state.own == (pid, raw):
            return
        try:
            if pid == 196:
                state.locked = Reader(raw).varuint()
                if room:
                    room.owns_lock = False
                    room.abort = True
            elif pid == 308:
                hide, parts = wire.hud_state(raw)
                if hide:
                    state.hidden.update(parts)
                else:
                    state.hidden.difference_update(parts)
                if room:
                    room.hidden.difference_update(parts)
                    room.other_hud.update(parts)
            elif raw[:1] == b'\1' or raw[:3] == b'\0\1\1':
                state.camera = raw[0] == 1
                if room:
                    room.owns_camera = False
                    room.abort = True
        except ValueError:
            if room:
                room.abort = True

    @event_handler(priority=EventPriority.MONITOR, ignore_cancelled=True)
    def incoming(self, event: PacketReceiveEvent):
        if not self.rooms or event.packet_id not in (44, 144) or event.player is None:
            return
        room = self.rooms.get(self.p._who(event.player))
        if not room or room.abort or room.sign:
            return
        raw = bytes(event.payload)
        if event.packet_id == 44:
            if raw[:1] == b'\1' and room.canvas is not None:
                room.actions.append('hit')
            return
        try:
            flags, mode = wire.input_flags(raw)
        except ValueError:
            return
        if 1 <= mode <= 5:
            room.view.mode = mode
        if 63 in flags:  # raw sneak press survives movement lock
            room.actions.append('back')
        elif 60 in flags and room.canvas is not None:
            room.actions.append('accept')

    @event_handler(priority=EventPriority.HIGHEST, ignore_cancelled=True)
    def sign_reply(self, event: PacketReceiveEvent):
        # Consume only the current viewer's private BlockActorData reply.
        # No chat interception, disk writes or game API calls from this hook.
        if not self.rooms or event.packet_id != 56 or event.player is None:
            return
        room = self.rooms.get(self.p._who(event.player))
        sign = room.sign if room else None
        if sign is None or not sign.opened:
            return
        raw = bytes(event.payload)
        if raw.startswith(wire.position(sign.pos)):
            event.cancel()
            if sign.reply is None:
                sign.reply = raw if len(raw) <= 8192 else b''

    @event_handler(priority=EventPriority.MONITOR, ignore_cancelled=True)
    def held(self, event: PlayerItemHeldEvent):
        if self.rooms:
            room = self.rooms.get(self.p._who(event.player))
            if room and not room.syncing and not room.sign:
                room.actions.append(event.new_slot)

    def _guard(self, event):
        if self.rooms and self.p._who(event.player) in self.rooms:
            event.cancel()

    @event_handler
    def interact(self, event: PlayerInteractEvent):
        self._guard(event)

    @event_handler
    def interact_actor(self, event: PlayerInteractActorEvent):
        self._guard(event)

    @event_handler
    def drop(self, event: PlayerDropItemEvent):
        self._guard(event)

    @event_handler
    def place(self, event: BlockPlaceEvent):
        self._guard(event)

    @event_handler
    def breaking(self, event: BlockBreakEvent):
        self._guard(event)

    @event_handler(ignore_cancelled=True)
    def damage(self, event: ActorDamageEvent):
        if not self.rooms:
            return
        attacker = event.damage_source.damaging_actor
        if isinstance(attacker, Player) and self.p._who(attacker) in self.rooms:
            event.cancel()
        elif isinstance(event.actor, Player) and self.p._who(event.actor) in self.rooms:
            self.p.wardrobe.invalidate(event.actor)

    @event_handler(ignore_cancelled=True)
    def teleport(self, event: PlayerTeleportEvent):
        if self.rooms:
            self.p.wardrobe.invalidate(event.player)

    @event_handler
    def dimension(self, event: PlayerDimensionChangeEvent):
        if self.rooms:
            self.p.wardrobe.invalidate(event.player)

    @event_handler
    def death(self, event: PlayerDeathEvent):
        if self.rooms:
            self.p.wardrobe.invalidate(event.player)

    def _skin(self, player, room):
        who = self.p._who(player)
        cape = self.p.capes.get(room.selected.id)
        capture = self.p.engine.capture_for(who)
        if (not capture or not cape or not cape.enabled or
                not (self.p._allowed(player, cape) or (cape.id in room.menu.locked and
                     self.p.manager.can_preview(self.p._identity(player), cape)))
                or cape.pixels.digest != room.selected.digest):
            raise ValueError("The preview is no longer available")
        return capture.skin.with_cape(cape.pixels, self.p.engine.options_for(who))

    def present(self, player, token, catalogue):
        who = self.p._who(player)
        view = self.views.setdefault(who, ViewState())
        view.device = platform(getattr(player, 'device_os', ''))
        def decline(message):
            self.p.wardrobe.close(player, token)
            self.p._tell(player, message)
            return True
        if not catalogue.entries:
            return decline("No matching capes are available to you.")
        if self.p.engine.fault or self.p.engine.paused:
            return decline("Cape updates are currently disabled.")
        if self.preset is None or not self.p.engine.capture_for(who):
            return decline("Waiting for your camera presets and skin. Try reconnecting.")
        if view.camera or view.locked:
            return decline("Finish the current camera or movement sequence first.")
        if not player.is_on_ground or player.is_in_water:
            return decline("Stand on dry ground to open the wardrobe.")
        stage = _stage(player)
        if stage is None:
            return decline("No clear space for the preview here. Try a different location.")
        loc = player.location
        index = next((i for i, e in enumerate(catalogue.entries) if e.id == catalogue.equipped), 0)
        room = Room(token, catalogue, index, player.inventory.held_item_slot,
                    (loc.x, loc.y, loc.z), stage, player.dimension.type.value, view, self.preset)
        manager = getattr(self.p, "manager", None)
        if manager and getattr(manager, "progress", None) and catalogue.landing != "filtered":
            RewardsMenu(room.menu, manager, self.p._identity(player))
        skin = self._skin(player, room)
        self.rooms[who] = room
        x, y, z = stage
        server = self.p.server
        frame = server.create_block_data('minecraft:glow_frame', {
            'facing_direction': 2, 'item_frame_map_bit': True, 'item_frame_photo_bit': False})
        light = server.create_block_data('minecraft:sea_lantern')
        dark = server.create_block_data('minecraft:black_concrete')

        def block(pos, data):
            room.blocks.append(pos)
            self._send(player, room, 21, wire.update(pos, data.runtime_id))

        room.owns_lock = True
        self._send(player, room, 196, varuint(wire.MOVEMENT))
        for j in range(-2, 3):
            for i in range(-6, 6):
                block((x+i, y+j, z+1), light if -2 <= i <= 1 and -1 <= j <= 1 else dark)
        for n in range(12):
            pos = x+1-n % 4, y+1-n//4, z
            block(pos, frame)
            self._send(player, room, 56, wire.frame(pos, room.view.map_id+n))
        self._send(player, room, PLAYER_LIST, wire.add_skin(room.model, room.actor, skin))
        self._send(player, room, 12, wire.add_model(room.model, room.actor,
                                                   (x-.86, y-.21, z+.49), room.angle, .72))
        self._sync_slot(player, room)
        return True

    @staticmethod
    def _sync_slot(player, room):
        # Touch needs a neutral slot so tapping the same control works twice.
        focus = room.index if room.menu.gallery else room.menu.page.focus
        target = 4 if room.view.kind == 'TOUCH' else focus % art.PAGE
        if player.inventory.held_item_slot != target:
            room.syncing = True
            try:
                player.inventory.held_item_slot = target
            finally:
                room.syncing = False

    def _paint(self, player, room, changed):
        first = room.canvas is None
        skin = self._skin(player, room) if changed else None
        kind = room.view.kind
        canvas = art.render(room.catalogue, room.index, menu=room.menu, device=room.view.device,
                            kind=kind, editing=room.sign is not None)
        for i, data, rect in art.changes(room.canvas, canvas):
            self._send(player, room, 67, wire.map_data(room.view.map_id+i, room.dimension, data,
                                                      create=first, **rect))
        if skin is not None:
            self._send(player, room, PLAYER_SKIN, make_skin_packet(room.model, skin))
        if first:
            room.hidden = set(wire.HUD_PARTS - room.view.hidden)
            if kind == 'TOUCH':
                room.hidden.discard(5)
            if room.hidden:
                self._send(player, room, 308, wire.hud(True, room.hidden))
            x, y, z = room.stage
            room.owns_camera = True
            self._send(player, room, 300, wire.camera(room.preset, (x, y+.5, z-2.1)))
            self._send(player, room, 300, wire.fov())
        elif kind != room.drawn_kind and 5 not in room.other_hud and 5 not in room.view.hidden:
            if kind == 'TOUCH' and 5 in room.hidden:
                room.hidden.remove(5)
                self._send(player, room, 308, wire.hud(False, {5}))
            elif kind != 'TOUCH' and 5 not in room.hidden:
                room.hidden.add(5)
                self._send(player, room, 308, wire.hud(True, {5}))
        room.canvas = canvas
        room.drawn_kind = kind

    def _begin_search(self, player, room):
        # The editor closes immediately when the sign is far from the real
        # player. Use a verified air cell within reach, never a real sign.
        loc = player.location
        x, y, z = floor(loc.x), floor(loc.y), floor(loc.z)
        nearby = ((x+dx, y, z+dz) for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1), (0, 0)))
        pos = next((v for v in nearby if player.dimension.get_block_at(*v).type == 'minecraft:air'), None)
        if pos is None:
            room.menu.message = 'Need a clear space nearby'
            return
        sign = self.p.server.create_block_data('minecraft:standing_sign')
        room.sign = SearchSign(pos)
        room.actions.clear()
        room.blocks.append(pos)
        self._send(player, room, 21, wire.update(pos, sign.runtime_id))
        self._send(player, room, 56, wire.search_sign(pos))

    def _search_step(self, player, room):
        sign = room.sign
        if not sign.opened:
            sign.opened = True
            self._send(player, room, 303, wire.position(sign.pos) + b'\1')
            return False
        if sign.reply is None and monotonic()-sign.started < 75:
            return False
        room.sign = None
        room.actions.clear()
        block = player.dimension.get_block_at(*sign.pos)
        self._send(player, room, 21, wire.update(sign.pos, block.data.runtime_id))
        room.blocks.remove(sign.pos)
        if sign.reply is None:
            room.menu.message = 'Timed out - try again'
            return True
        try:
            query = normalize_query(wire.sign_text(sign.reply, sign.pos))
        except ValueError:
            room.menu.message = 'Invalid text - try again'
            return True
        if query:
            found = room.menu.search(query)
            if found:
                room.browse(found, f'{len(found)} / {query}')
            else:
                room.menu.message = 'No matches - try again'
        return True

    def _choose_row(self, player, room):
        row = room.menu.choose()
        if row is None:
            page = room.menu.page
            if page.kind in ("goals", "reward") and page.rows[0].entries:
                # The actor on the goal screen wears the featured reward. The
                # token still only covers designs currently owned by the player.
                room.catalogue = Catalogue(page.rows[0].entries, room.menu.library.equipped)
                room.index = 0
            return
        if row.action == 'exit':
            self.p.wardrobe.close(player, room.token)
        elif row.action == 'gallery':
            room.browse(row.entries, '' if row.entries is room.menu.library.entries else row.title)
        elif row.action == 'link':
            show_link(self.p, player, room.menu, int(row.section))
        elif row.action == 'search':
            self._begin_search(player, room)

    def _turn(self, player, room):
        now = monotonic()
        if now-room.last_turn < .2:
            return
        room.angle = (room.angle+90) % 360
        room.last_turn = now
        x, y, z = room.stage
        # AddPlayer takes feet. MovePlayer uses the unscaled eye offset.
        self._send(player, room, 19, wire.move_model(
            room.actor, (x-.86, y+1.41, z+.49), room.angle))

    def control(self, player, verb, args):
        if verb not in ('prev', 'next', 'page', 'turn', 'equip', 'close'):
            return False
        room = self.rooms.get(self.p._who(player))
        if not room:
            self.p._tell(player, "Open /capes first.")
        elif verb == 'close':
            self.p.wardrobe.close(player, room.token)
        elif room.sign:
            self.p._tell(player, "Finish the search first.")
        elif verb == 'page':
            pages = (len(room.catalogue.entries)+8)//9
            try:
                page = int(args[0]) if len(args) == 1 else 0
            except ValueError:
                page = 0
            if 1 <= page <= pages:
                room.actions.append(('page', page-1))
            else:
                self.p._tell(player, f"Use /capes page <1-{pages}>.")
        else:
            room.actions.append(verb)
        return True

    def _step(self, player, room):
        loc = player.location
        api = self.p.wardrobe
        if (room.abort or self.p.engine.fault or self.p.engine.paused or
                player.dimension.type.value != room.dimension or
                any(abs(a-b) > .75 for a, b in zip(room.origin, (loc.x, loc.y, loc.z))) or
                not api.active(player, room.token, renew=bool(room.actions or
                               (room.sign and room.sign.reply is not None)))):
            api.close(player, room.token)
            return
        if room.delay:
            room.delay -= 1
            if room.delay:
                return
        before = room.selected.id
        menu = room.menu
        repaint = room.canvas is None or room.drawn_kind != room.view.kind
        if room.sign:
            if not self._search_step(player, room):
                return
            repaint = True
        elif room.canvas is None and menu.library.landing == 'search':
            self._begin_search(player, room)
        for _ in range(len(room.actions)):
            action = room.actions.popleft()
            if isinstance(action, int) and room.view.kind == 'TOUCH':
                action = {0: 'prev', 1: 'next', 2: 'accept', 3: 'back', 5: 'turn'}.get(action)
                if not action:
                    continue
            if action == 'back':
                room.actions.clear()
                # A direct query opened with a restricted token. Start a new
                # session for the full menu instead of extending that token.
                if menu.library.landing == 'filtered':
                    self.p._menu(player)
                    return
                if not menu.back():
                    api.close(player, room.token)
                    return
                repaint = True
                break
            if action in ('accept', 'hit', 'equip'):
                if not menu.gallery:
                    if action == 'equip':
                        continue
                    self._choose_row(player, room)
                    if self.p._who(player) not in self.rooms:
                        return
                    room.actions.clear()
                    repaint = True
                    break
                if action == 'hit':
                    self._turn(player, room)
                elif before == room.selected.id and room.canvas is not None:
                    if before in menu.locked:
                        menu.back()
                        room.actions.clear()
                        repaint = True
                        break
                    if not api.select(player, room.token, before):
                        self.p._tell(player, "Cape unchanged. Reopen /capes to try again.")
                    return
            elif action == 'turn':
                if menu.gallery:
                    self._turn(player, room)
            elif isinstance(action, tuple):
                menu.gallery = True
                room.index = action[1]*art.PAGE
                repaint = True
            elif not menu.gallery:
                if isinstance(action, int):
                    menu.page.slot(action)
                else:
                    menu.page.move(1 if action == 'next' else -1)
                repaint = True
            elif isinstance(action, int):
                room.pick(action)
            else:
                step = 1 if action == 'next' else -1
                room.index = (room.index + step) % len(room.catalogue.entries)
        self._sync_slot(player, room)
        if repaint or room.selected.id != before:
            self._paint(player, room, room.selected.id != before)

    def tick(self):
        if not self.rooms:
            return
        online = self.p._online()
        for who, room in tuple(self.rooms.items()):
            player = online.get(who)
            if player is None:
                self.forget(who)
                continue
            try:
                self._step(player, room)
            except Exception as exc:
                self.p.wardrobe.close(player, room.token)
                self.p.logger.warning("Closed a wardrobe after " + type(exc).__name__)
                self.p._tell(player, "Preview closed. Reopen /capes to refresh your catalogue.")

    def forget(self, who):
        self.rooms.pop(who, None)
        self.views.pop(who, None)

    def dismiss(self, who, token):
        room = self.rooms.get(who)
        if not room or token != room.token:
            return
        self.rooms.pop(who)
        player = self.p._online().get(who)
        if not player:
            return
        # Release camera and input first. One failed send must never strand
        # the viewer or prevent the rest of the cleanup.
        failed = False
        def send(pid, data):
            nonlocal failed
            try:
                self._send(player, room, pid, data)
            except Exception:
                failed = True

        if room.owns_camera:
            send(300, wire.fov(clear=True))
            send(300, wire.camera_clear())
        if room.owns_lock:
            send(196, varuint(room.view.locked))
        if room.hidden:
            send(308, wire.hud(False, room.hidden))
        send(14, wire.signed(room.actor, 64))
        send(PLAYER_LIST, wire.remove_skin(room.model))
        try:
            if player.inventory.held_item_slot != room.original_slot:
                player.inventory.held_item_slot = room.original_slot
        except Exception:
            failed = True
        if player.dimension.type.value == room.dimension:
            for pos in reversed(room.blocks):
                try:
                    data = player.dimension.get_block_at(*pos).data
                    send(21, wire.update(pos, data.runtime_id))
                except Exception:
                    failed = True
        if failed:
            self.p.logger.warning("One or more private wardrobe updates could not be restored.")
