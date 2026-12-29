"""Offline checks for the packet-only wardrobe and per-player cleanup."""
from dataclasses import replace
from importlib.resources import files
from types import SimpleNamespace as NS
from unittest.mock import Mock
from uuid import UUID

import pytest

from endstone_oni_capes import plugin, studio, studio_art as art, studio_wire as wire
from endstone_oni_capes.binary import Reader, text, varuint
from endstone_oni_capes.catalogue import load_catalogue
from endstone_oni_capes.studio_menu import Menu, input_kind, platform
from endstone_oni_capes.wardrobe import WardrobeAPI


@pytest.fixture(scope='module')
def catalogue():
    return load_catalogue(files('endstone_oni_capes').joinpath('assets'))


class Viewer:
    def __init__(self, number):
        self.unique_id = str(UUID(int=number))
        self.location = NS(x=-3.4, y=64, z=5.9)
        self.inventory = NS(held_item_slot=5)
        self.dimension = NS(type=NS(value=0), get_block_at=lambda *p: NS(
            type='minecraft:air', data=NS(runtime_id=123)))
        self.is_on_ground = True
        self.is_in_water = False
        self.device_os = 'Windows'
        self.sent, self.messages = [], []
        self.fail = None
        self.allowed = True

    def has_permission(self, name):
        return self.allowed and name == 'oni_capes.use'

    def send_message(self, message):
        self.messages.append(message)

    def send_packet(self, pid, data):
        if self.fail == pid:
            raise OSError('test send failure')
        self.sent.append((pid, data))
        self.studio.outgoing(NS(player=self, packet_id=pid, payload=data))

    def send_form(self, *args):
        pytest.fail('Wardrobe attempted to open a form')

    def packets(self, pid):
        return [data for packet_id, data in self.sent if packet_id == pid]


class Server:
    _running = _ready = _protocol_ok = True
    _protocol = _codec_protocol = 2259
    _identity = _who = staticmethod(lambda viewer: viewer.unique_id)
    _tell = staticmethod(lambda player, message: player.send_message(message))
    _menu = plugin.OniCapes._menu
    on_command = plugin.OniCapes.on_command
    native_forms = None
    now = 0

    def __init__(self, capes):
        self.capes = dict(capes)
        self.a, self.b = Viewer(1), Viewer(2)
        self.preferences = {self.a.unique_id: 'kingdom_crest'}
        self._select = Mock(return_value=True)
        self._allowed = Mock(return_value=True)
        self._sync_management = Mock()
        self.logger = Mock()
        self.server = NS(create_block_data=lambda *args: NS(runtime_id=0xfedcba98))
        fake_skin = NS(with_cape=lambda pixels, opts: pixels.digest.encode())
        self.engine = NS(fault='', paused=False, note_own_send=Mock(),
                         capture_for=lambda who: NS(skin=fake_skin), options_for=lambda who: None)
        self.wardrobe = WardrobeAPI(self, lambda: self.now)
        self.studio = self.a.studio = self.b.studio = studio.Studio(self)
        self.studio.preset = 3

    def _online(self):
        return {p.unique_id: p for p in (self.a, self.b)}

    def command(self, *args):
        assert self.on_command(self.a, NS(name='capes'), list(args))

    def draw(self):
        self.studio.tick()
        self.studio.tick()

    def enter(self):
        self.command()
        self.draw()
        room = self.studio.rooms[self.a.unique_id]
        assert not room.menu.gallery and room.menu.page.focus == 0
        assert len(self.a.packets(67)) == 12
        self.receive(144, input_packet(60))
        self.draw()
        assert room.menu.gallery
        self._select.assert_not_called()
        return room

    def receive(self, pid, data):
        self.studio.incoming(NS(player=self.a, packet_id=pid, payload=data))

    def slot(self, number):
        self.a.inventory.held_item_slot = number - 1
        self.studio.held(NS(player=self.a, new_slot=number - 1))
        self.draw()

    def key(self, flag, mode=1):
        self.receive(144, input_packet(flag, mode=mode))
        self.draw()

    def sign(self, player, data):
        event = NS(player=player, packet_id=56, payload=data, cancel=Mock())
        self.studio.sign_reply(event)
        return event.cancel.called


@pytest.fixture
def game(catalogue, monkeypatch):
    monkeypatch.setattr(plugin, 'Player', Viewer)
    monkeypatch.setattr(studio, 'Player', Viewer)
    return Server(catalogue)


def input_packet(*flags, mode=1):
    return (bytes(32) + varuint(len(flags)) + b''.join(wire.signed(i) for i in flags)
            + varuint(mode) + b'\2\0' + bytes(55))


def sign_packet(pos, query, **changes):
    fields = {'id': 'Sign', 'x': pos[0], 'y': pos[1], 'z': pos[2],
              'FrontText': {'Text': query}, 'BackText': {'Text': 'ignored'}}
    fields.update(changes)
    return wire.position(pos) + wire._nbt('', fields)


@pytest.mark.parametrize('label,device,default', [
    ('Windows', 'PC', 'KEYS'), ('macOS', 'PC', 'KEYS'), ('Linux', 'PC', 'KEYS'),
    ('Android', 'MOBILE', 'TOUCH'), ('iOS', 'MOBILE', 'TOUCH'), ('Amazon', 'MOBILE', 'TOUCH'),
    ('Windows Phone', 'MOBILE', 'TOUCH'), ('Xbox', 'CONSOLE', 'PAD'),
    ('PlayStation', 'CONSOLE', 'PAD'), ('Nintendo Switch', 'CONSOLE', 'PAD'),
    ('Switch', 'CONSOLE', 'PAD'), ('Other', 'UNKNOWN', 'GENERIC')])
def test_reported_device_and_independent_control_profile(label, device, default):
    assert platform(label) == device
    assert input_kind(device, 0) == default
    assert [input_kind(device, n) for n in range(1, 6)] == ['KEYS', 'TOUCH', 'PAD', 'PAD', 'PAD']


def test_pc_switches_inputs_and_preserves_external_hotbar_changes(game):
    game.command()
    game.draw()
    a = game.a
    room = game.studio.rooms[a.unique_id]
    assert 5 in room.hidden
    for mode, kind in [(3, 'PAD'), (2, 'TOUCH'), (1, 'KEYS')]:
        old = room.canvas
        game.receive(144, input_packet(mode=mode))
        game.draw()
        assert game.studio.controls(a) == f'PC / {kind}'
        assert room.canvas != old and room.drawn_kind == kind
        assert (5 in room.hidden) == (kind != 'TOUCH')
        assert a.inventory.held_item_slot == (4 if kind == 'TOUCH' else 0)
    assert a.packets(308)[-2:] == [wire.hud(False, {5}), wire.hud(True, {5})]
    a.send_packet(308, wire.hud(True, {5}))
    game.receive(144, input_packet(mode=2))
    game.draw()
    game.key(63, mode=2)
    assert not game.studio.rooms
    assert a.packets(308)[-1] == wire.hud(False, wire.HUD_PARTS - {5})
    assert a.inventory.held_item_slot == 5


def test_touch_repeated_taps_preview_turn_equip_and_exit(game):
    a = game.a
    a.device_os = 'Android'
    game.command()
    game.receive(144, input_packet(mode=2))
    game.draw()
    room = game.studio.rooms[a.unique_id]
    assert game.studio.controls(a) == 'MOBILE / TOUCH'
    assert 5 not in room.hidden and 3 not in room.hidden
    assert a.inventory.held_item_slot == 4
    game.slot(6)
    assert not room.menu.gallery and room.angle == 20
    game.slot(2)
    game.slot(2)
    assert room.menu.page.focus == 2 and a.inventory.held_item_slot == 4
    game.slot(1)
    game.slot(3)
    assert room.sign.opened
    assert game.sign(a, sign_packet(room.sign.pos, 'winter'))
    game.draw()
    assert room.menu.gallery and room.selected.id == 'winter_pine'
    game.slot(6)
    assert room.angle == 110
    game.slot(4)
    assert not room.menu.gallery
    game.slot(4)
    assert not game.studio.rooms and a.inventory.held_item_slot == 5
    game._select.assert_not_called()
    game.command()
    game.draw()
    game.slot(3)
    game.slot(2)
    game.slot(2)
    preview = game.studio.rooms[a.unique_id]
    assert preview.index == 3
    game.slot(3)
    game._select.assert_called_once_with(a, preview.selected.id)
    assert not game.studio.rooms and a.inventory.held_item_slot == 5


def test_controller_collections_and_back_without_typing(game):
    game.a.device_os = 'Switch'
    game.command()
    game.receive(144, input_packet(mode=3))
    game.draw()
    room = game.studio.rooms[game.a.unique_id]
    assert game.studio.controls(game.a) == 'CONSOLE / PAD'
    for name, target in [('Collections', 3), ('Seasons', 3), ('Winter', 5)]:
        for number in range(2, target + 1):
            game.slot(number)
        assert room.menu.page.rows[room.menu.page.focus].title == name
        game.key(60, mode=3)
    assert room.menu.gallery and room.menu.filter_label == 'Winter'
    assert len(room.catalogue.entries) == 10
    assert all(entry.category == 'Season | Winter' for entry in room.catalogue.entries)
    for title, focus in [('Seasons', 4), ('COLLECTIONS', 2), ('WARDROBE', 2)]:
        game.key(63, mode=3)
        assert not room.menu.gallery
        assert (room.menu.page.title, room.menu.page.focus) == (title, focus)
    game.slot(4)
    game.key(60, mode=3)
    assert not game.studio.rooms and not game.a.packets(303)
    game._select.assert_not_called()


def test_collection_pagination_and_access_filtered_counts(game):
    game._allowed.side_effect = lambda p, c: c.category != 'Holiday | Christmas'
    menu = Menu(game.wardrobe.catalogue(game.a))
    menu.page.slot(2)
    menu.choose()
    menu.page.slot(3)
    menu.choose()
    page = menu.page
    assert len(page.rows) == 20 and page.rows[0].detail == '190'
    assert all(row.title != 'Christmas' for row in page.rows)
    for direction in [1, -1]:
        for i in range(len(page.rows)):
            page.slot((page.focus+direction) % 9)
            assert page.focus == direction * (i+1) % len(page.rows)


def test_search_consumes_only_the_editors_reply_and_returns_to_browse(game):
    a = game.a
    game.command()
    game.draw()
    room = game.studio.rooms[a.unique_id]
    game.slot(2)
    game.receive(144, input_packet(60))
    game.studio.tick()
    pos = room.sign.pos
    raw = sign_packet(pos, 'WiNtEr\n\n\n')
    assert not game.sign(a, raw) and not room.sign.opened
    game.draw()
    assert room.sign.opened and a.packets(303) == [wire.position(pos) + b'\1']
    assert not game.sign(game.b, raw)
    assert not game.sign(a, sign_packet((0, 0, 0), 'winter'))
    assert not room.sign.reply
    game.key(60)
    game.slot(4)
    assert room.menu.page.focus == 1 and not room.menu.gallery
    assert game.sign(a, raw)
    assert game.sign(a, sign_packet(pos, 'summer'))
    game.draw()
    assert room.sign is None and pos not in room.blocks and not game.sign(a, raw)
    assert a.packets(21)[-1] == wire.update(pos, 123)
    assert room.menu.gallery and len(room.catalogue.entries) == 24
    assert room.selected.id == 'winter_pine'
    assert not game.b.sent and not a.messages and not a.packets(100) and not a.packets(9)
    game.key(63)
    assert room.menu.page.focus == 1 and not room.menu.gallery
    game.slot(1)
    game.receive(144, input_packet(60))
    game.receive(144, input_packet(60))
    game.draw()
    assert room.menu.gallery and not room.menu.filter_label and len(room.catalogue.entries) == 300
    game._select.assert_not_called()


def test_search_honors_access_and_rechecks_before_equipping(game):
    game._allowed.side_effect = lambda p, c: c.id != 'winter_pine'
    game.command('search')
    game.draw()
    game.draw()
    room = game.studio.rooms[game.a.unique_id]
    assert game.sign(game.a, sign_packet(room.sign.pos, 'winter'))
    game.draw()
    assert len(room.catalogue.entries) == 23 and room.selected.id == 'candy_cane'
    game._allowed.side_effect = lambda p, c: False
    game.key(60)
    game._select.assert_not_called()
    assert not game.studio.rooms


@pytest.mark.parametrize('query,message', [
    ('\n\n\n', ''), ('/give @s diamond', 'No matches'), ('z'*81, 'Invalid text'),
    ('\xa7bHello', 'Invalid text'), ('x'*9000, 'Invalid text'), (None, 'Timed out')])
def test_search_cancel_invalid_no_matches_and_retry(game, query, message):
    game.command()
    game.draw()
    game.slot(2)
    game.key(60)
    room = game.studio.rooms[game.a.unique_id]
    pos = room.sign.pos
    if query is None:
        room.sign.started -= 76
    else:
        assert game.sign(game.a, sign_packet(pos, query))
    game.draw()
    assert not room.sign and not room.menu.gallery and room.menu.page.focus == 1
    assert message in room.menu.message and not game.a.messages
    assert game.a.packets(21)[-1] == wire.update(pos, 123)
    game.key(60)
    assert room.sign.opened and len(game.a.packets(303)) == 2
    game.studio.teleport(NS(player=game.a))
    assert not game.studio.rooms and not game.sign(game.a, sign_packet(pos, 'winter'))
    assert wire.update(pos, 123) in game.a.packets(21)[-73:]
    game._select.assert_not_called()


def test_no_air_for_search_leaves_menu_usable(game):
    game.command()
    game.draw()
    game.a.dimension.get_block_at = lambda *p: NS(type='minecraft:stone', data=NS(runtime_id=222))
    game.slot(2)
    game.key(60)
    room = game.studio.rooms[game.a.unique_id]
    assert room.sign is None and 'clear space' in room.menu.message and not game.a.packets(303)
    game.slot(1)
    game.key(60)
    assert room.menu.gallery


def test_bounded_sign_decoder_and_multi_line_text():
    pos = (30, -25, -452)
    raw = sign_packet(pos, 'winter\npine\n\n')
    assert wire.sign_text(raw, pos) == 'winter pine'
    for bad in (raw[:-1], raw+b'\0', raw+bytes(8192), sign_packet(pos, 'abc', x=29),
                sign_packet(pos, 'abc', id='Chest'), sign_packet(pos, 'abc', FrontText={}),
                sign_packet(pos, 'abc', FrontText={'Text': {'sub': 'nested'}})):
        with pytest.raises(ValueError):
            wire.sign_text(bad, pos)


def test_back_from_direct_search_refreshes_restricted_catalogue(game):
    game.command('search', 'oni_shadow')
    game.draw()
    old = game.studio.rooms[game.a.unique_id]
    assert old.menu.gallery and len(old.menu.library.entries) == 1
    game.key(63)
    game.draw()
    new = game.studio.rooms[game.a.unique_id]
    assert new.token != old.token and not new.menu.gallery
    assert len(new.menu.library.entries) == 300
    assert not game.wardrobe.select(game.a, old.token, 'kingdom_crest')
    game._select.assert_not_called()


def test_dynamic_camera_preset_and_2259_input_headers():
    raw = b'\2' + text('other') + b'\0' + bytes(22) + text('minecraft:free') + b'\0' + bytes(22)
    assert wire.camera_presets(raw)['minecraft:free'] == 1
    for bad in (raw[:-1], raw+b'\0', b'\xff'*6):
        with pytest.raises(ValueError):
            wire.camera_presets(bad)
    assert wire.input_flags(input_packet(48, 50, 59, 60)) == ({48, 50, 59, 60}, 1)
    with pytest.raises(ValueError):
        wire.input_flags(input_packet(66))
    assert wire.hud_state(wire.hud(True, {1, 5, 8})) == (True, {1, 5, 8})


def test_map_creation_id_rgba_and_bounds():
    data = bytes([21, 40, 58, 255])
    key = (1 << 47)+1
    r = Reader(wire.map_data(key, 2, data, w=1, h=1, x=7, y=9, create=True))
    assert r.varuint(64) == key*2
    assert r.take(7) == b'\2\1\0\0\0\1\1'
    assert r.varuint(64) == key*2
    assert r.take(4) == b'\1\0\0\0'
    for expected in (1, 1, 7, 9):
        assert r.boolean() and r.varuint() == expected*2
    assert r.take(2) == b'\1\1' and r.take(4) == data
    r.finish()
    for x, w in ((128, 1), (-1, 1), (0, 0), (127, 2), (0, 2)):
        with pytest.raises(ValueError):
            wire.map_data(key, 0, data, x=x, w=w, h=1)


def test_delta_tiles_reconstruct_the_gallery(game):
    data = game.wardrobe.catalogue(game.a)
    old = art.render(data, 0)
    assert list(art.changes(old, old)) == []
    tiles = [bytearray(t) for t in art.tiles(old)]
    assert len(tiles) == 12
    for index in (1, 8, 9, 73, 299, 0):
        new = art.render(data, index)
        rects = list(art.changes(old, new))
        assert 0 < len(rects) <= 12
        if index == 1:
            assert sum(len(data) for _, data, _ in rects) < len(new)//4
        for i, pixels, rect in rects:
            x, y, w, h = (rect[k] for k in ('x', 'y', 'w', 'h'))
            assert len(pixels) == w*h*4
            for row in range(h):
                start = ((y+row)*128+x)*4
                tiles[i][start:start+w*4] = pixels[row*w*4:(row+1)*w*4]
        assert tiles == list(art.tiles(new))
        old = new


def test_gallery_open_preview_rotate_and_cancel(game):
    room = game.enter()
    a = game.a
    assert room.selected.id == 'kingdom_crest'
    assert a.inventory.held_item_slot == 1
    assert len(a.packets(67)) > 12 and len(a.packets(56)) == 12
    assert a.packets(196) == [b'\4']
    assert len(a.packets(12)) == 1
    assert a.packets(300)[0] == wire.camera(3, (-4, 220.5, 2.9))
    assert not game.b.sent
    game.studio.held(NS(player=a, new_slot=2))
    game.receive(44, b'\1'+bytes(14))
    game.draw()
    assert room.angle == 110 and len(a.packets(19)) == 1
    assert room.selected.id == 'ember_phoenix' and len(a.packets(93)) == 1
    assert game.engine.note_own_send.call_count == 2
    game.receive(144, input_packet(62, 63))
    game.draw()
    assert not room.menu.gallery and game.studio.rooms
    game.receive(144, input_packet(62, 63))
    game.draw()
    assert not game.studio.rooms
    assert a.inventory.held_item_slot == 5
    assert a.packets(300)[-2:] == [wire.fov(True), wire.camera_clear()]
    assert a.packets(196)[-1] == b'\0'
    assert a.packets(308)[-1] == wire.hud(False)
    assert a.packets(14) == [wire.signed(room.actor, 64)]
    assert a.packets(63)[-1] == wire.remove_skin(room.model)
    assert len(a.packets(21)) == len(room.blocks)*2
    assert a.packets(21)[-1] == wire.update(room.blocks[0], 123)
    assert {pid for pid, data in a.sent} == {12, 14, 19, 21, 56, 63, 67, 93, 196, 300, 308}
    game._select.assert_not_called()


def test_early_page_change_updates_model_and_jump_only_commits_visible_design(game):
    game.command()
    game.command('page', '34')
    game.draw()
    room = game.studio.rooms[game.a.unique_id]
    assert room.index == 297
    assert room.selected.digest.encode() in game.a.packets(93)[0]
    game.command('next')
    game.receive(144, input_packet(59, 60))
    game.draw()
    game._select.assert_not_called()
    assert room.index == 298
    game.receive(144, input_packet(59, 60))
    game.draw()
    game.receive(144, input_packet(59, 60))
    game._select.assert_called_once_with(game.a, room.selected.id)
    assert not game.studio.rooms


def test_page_wrap_and_search(game):
    room = game.enter()
    for i in range(300):
        here = room.index
        room.pick((here+1) % 9)
        assert room.index == (here+1) % 300
    for i in range(300):
        here = room.index
        room.pick((here-1) % 9)
        assert room.index == (here-1) % 300
    game.command('search', 'oni_shadow')
    game.draw()
    second = game.studio.rooms[game.a.unique_id]
    assert room.view.map_id == second.view.map_id and room.model != second.model
    assert second.selected.id == 'oni_shadow'
    assert not game.wardrobe.select(game.a, room.token, 'oni_shadow')
    game.command('close')
    assert not game.studio.rooms
    game._select.assert_not_called()


def test_two_viewers_do_not_share_actors_inputs_or_maps(game):
    a = game.enter()
    assert game.wardrobe.open(game.b)
    game.draw()
    b = game.studio.rooms[game.b.unique_id]
    assert a.actor != b.actor and a.model != b.model and a.view.map_id != b.view.map_id
    existing = list(game.b.sent)
    game.command('next')
    game.draw()
    game.command('close')
    assert game.b.sent == existing
    assert list(game.studio.rooms) == [game.b.unique_id]
    game.wardrobe.stop()
    assert not game.studio.rooms and game.b.inventory.held_item_slot == 5


@pytest.mark.parametrize('reason', ['expire', 'damage', 'teleport', 'death', 'moved', 'disabled',
                                    'revoked', 'fault', 'camera', 'lock', 'shutdown', 'other_ui'])
def test_abort_and_conflict_cleanup(game, reason):
    room = game.enter()
    a = game.a
    if reason == 'expire':
        game.now = 120
    elif reason == 'damage':
        game.studio.damage(NS(actor=a, damage_source=NS(damaging_actor=None)))
    elif reason == 'teleport':
        game.studio.teleport(NS(player=a))
    elif reason == 'death':
        game.studio.death(NS(player=a))
    elif reason == 'moved':
        a.location.y += 1
    elif reason == 'disabled':
        game.capes[room.selected.id] = replace(game.capes[room.selected.id], enabled=False)
        game.command('equip')
    elif reason == 'revoked':
        a.allowed = False
    elif reason == 'fault':
        game.engine.fault = 'test'
    elif reason == 'camera':
        a.send_packet(300, wire.camera(5, (1, 2, 3)))
    elif reason == 'lock':
        a.send_packet(196, b'\6')
    elif reason == 'shutdown':
        game.wardrobe.stop()
    elif reason == 'other_ui':
        a.send_packet(100, b'external')
    game.draw()
    assert not game.studio.rooms
    assert a.packets(196)[-1] == (b'\6' if reason == 'lock' else b'\0')
    assert (wire.camera_clear() in a.packets(300)) == (reason != 'camera')
    assert a.inventory.held_item_slot == 5
    game._select.assert_not_called()


def test_hud_respects_other_plugins_and_interactions_are_scoped(game):
    game.a.send_packet(308, wire.hud(True, {4}))
    game.enter()
    game.a.send_packet(308, wire.hud(True, {6}))
    for p in (game.a, game.b):
        e = NS(player=p, cancel=Mock())
        game.studio.interact(e)
        assert e.cancel.called == (p is game.a)
    game.command('close')
    assert game.a.packets(308)[-1] == wire.hud(False, wire.HUD_PARTS - {4, 6})


@pytest.mark.parametrize('pid', [12, 56, 67, 300, 308])
def test_open_failure_unlocks_input(game, pid):
    game.a.fail = pid
    game.command()
    game.draw()
    assert not game.studio.rooms and game.a.packets(196)[-1] == b'\0'
    game._select.assert_not_called()


def test_no_resources_no_preview_no_form(game):
    game.command('search', 'no-such-cape')
    game.studio.preset = None
    game.command()
    assert not game.a.sent and not game.studio.rooms
    assert len(game.a.messages) == 2


def test_rewards_menu_controller_preview_link_and_one_use_selection(game, tmp_path):
    from endstone_oni_capes.catalogue import install_defaults
    from endstone_oni_capes.access_profile import install_restricted_profile
    from endstone_oni_capes.management import CatalogueManager
    from endstone_oni_capes.progression import PACKS

    install_defaults(tmp_path)
    game.manager = m = CatalogueManager(tmp_path, enable_progression=True)
    install_restricted_profile(m)
    game.capes = m.wearables()
    who = 'xuid:123'
    game._identity = lambda _: who
    game._allowed = lambda player, cape: m.allowed(who, cape, lambda _: False)
    game._backend = NS(config={'player_submissions': True, 'public_origin': 'https://example.test'})
    game.a.device_os = 'PlayStation'
    game.command()
    game.draw()
    room = game.studio.rooms[game.a.unique_id]
    assert len(room.menu.library.entries) == 5
    assert len(room.menu.locked) == 295
    assert all(e.id not in room.menu.locked for e in room.menu.search('winter'))
    assert not set(game.wardrobe._sessions[game.a.unique_id].digests).intersection(room.menu.locked)

    def open_row(label):
        assert not room.menu.gallery
        for _ in range(len(room.menu.page.rows)):
            if room.menu.page.rows[room.menu.page.focus].title == label:
                game.key(60, mode=3)
                game.receive(144, input_packet(mode=3))
                game.draw()
                return
            game.slot((room.menu.page.focus+1) % 9+1)
        pytest.fail(label)

    def back():
        game.key(63, mode=3)
        game.receive(144, input_packet(mode=3))
        game.draw()

    for label in ['Progression', 'Seasons', 'Winter', 'Preview capes']:
        open_row(label)
    assert room.menu.gallery and room.selected.id in PACKS["winter"].ids
    game.key(60, mode=3)
    game._select.assert_not_called()
    assert not room.menu.gallery and room.menu.page.kind == 'goals'
    game.receive(144, input_packet(mode=3))
    for _ in range(3):
        back()
    open_row('My designs')
    open_row('Link slot 1')
    assert room.menu.page.kind == 'code'
    code, address, _ = room.menu.page.info
    assert address == 'example.test/creator'
    assert m.link_creator(code)['selected'] == 1
    assert not game.a.packets(100)
    assert not any(code in text for text in game.a.messages)
    back()
    back()
    back()
    assert not game.studio.rooms

    m.act('progress_award', {'player': who, 'track': 'winter'})
    game.command()
    game.draw()
    room = game.studio.rooms[game.a.unique_id]
    for label in ['Progression', 'New rewards', 'Winter']:
        open_row(label)
    assert room.menu.page.kind == 'reward'
    assert not m.progress.unread(who)
    open_row('Choose a cape')
    game.key(60, mode=3)
    game._select.assert_called_once_with(game.a, PACKS['winter'].ids[0])
