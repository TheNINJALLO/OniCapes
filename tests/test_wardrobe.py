"""The catalogue contract can be tested independently of a client renderer."""
from copy import deepcopy
from dataclasses import replace
from importlib.resources import files
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from endstone_oni_capes import plugin
from endstone_oni_capes.access_profile import install_restricted_profile
from endstone_oni_capes.catalogue import install_defaults, load_catalogue, load_settings, patch_options
from endstone_oni_capes.engine import CapeEngine
from endstone_oni_capes.management import CatalogueManager
from endstone_oni_capes.storage import Preferences
from endstone_oni_capes.wardrobe import WardrobeAPI


@pytest.fixture(scope="module")
def catalogue():
    return load_catalogue(files("endstone_oni_capes").joinpath("assets"))


class Player:
    def __init__(self, key="one"):
        self.unique_id = key
        self.allowed = True
        self.messages = []

    def has_permission(self, permission):
        return self.allowed and permission == "oni_capes.use"

    def send_message(self, message):
        self.messages.append(message)

    def send_form(self, *args):
        pytest.fail("A server form was sent")

    def send_packet(self, *args):
        pytest.fail("An unsolicited packet was sent")


class Harness:
    _menu = plugin.OniCapes._menu
    on_command = plugin.OniCapes.on_command
    _who = _identity = staticmethod(lambda player: player.unique_id)
    _tell = staticmethod(lambda player, msg: player.send_message(msg))
    _ready = _running = _protocol_ok = True
    _protocol = 2259
    native_forms = None
    now = 0

    def __init__(self, capes):
        self.capes = dict(capes)
        self.blocked = set()
        self._sync_management = Mock()
        self._select = Mock(return_value=True)
        self.preferences = {"one": "kingdom_crest"}
        self.logger = Mock()
        self.wardrobe = WardrobeAPI(self, lambda: self.now)
        self.player = Player()
        self.present = Mock(return_value=True)

    def _allowed(self, player, cape):
        return cape.id not in self.blocked

    def invoke(self, *args):
        return self.on_command(self.player, SimpleNamespace(name="capes"), list(args))

    def start(self):
        self.wardrobe.bind(self.present)
        assert self.invoke("wardrobe")
        return self.present.call_args.args[1]


@pytest.fixture
def p(catalogue, monkeypatch):
    monkeypatch.setattr(plugin, "Player", Player)
    return Harness(catalogue)


def test_endstone_registers_public_command_and_staff_only_admin():
    from endstone.permissions import PermissionDefault
    from endstone.plugin.plugin_loader import _build_commands, _build_permissions

    commands = {c.name: c for c in _build_commands(deepcopy(plugin.OniCapes.commands))}
    permissions = {p.name: p.default for p in _build_permissions(deepcopy(plugin.OniCapes.permissions), None)}
    assert commands["capes"].aliases == ["cape"]
    assert commands["capes"].permissions == ["oni_capes.use"]
    assert permissions["oni_capes.use"] == PermissionDefault.TRUE
    assert commands["capesadmin"].permissions == ["oni_capes.admin"]
    assert permissions["oni_capes.admin"] == PermissionDefault.OP


def test_regular_player_opens_and_equips_kingdom_cape(p, tmp_path):
    install_defaults(tmp_path)
    p.manager = CatalogueManager(tmp_path)
    install_restricted_profile(p.manager)
    p.player.unique_id = "xuid:12345"
    p.player.is_op = False
    p.manager.remember(p.player.unique_id, "River")
    p._allowed = plugin.OniCapes._allowed.__get__(p)
    p._select = plugin.OniCapes._select.__get__(p)
    p._current_label = plugin.OniCapes._current_label.__get__(p)
    p._cooldowns = {}
    p.settings = load_settings(tmp_path)
    p.preferences = Preferences(tmp_path / "players.json")
    p._codec_protocol = p._protocol
    p.engine = CapeEngine(patch_options(p.settings), protocol=p._codec_protocol)
    p.capes = p.manager.live_capes()
    p.wardrobe.bind(p.present)
    assert p.invoke()
    player, token, view = p.present.call_args.args
    assert "tk_royal_standard" in {c.id for c in view.entries}
    assert p.wardrobe.select(player, token, "tk_royal_standard")
    assert p.engine.choices[player.unique_id] == p.capes["tk_royal_standard"].pixels
    assert Preferences(tmp_path / "players.json").get(player.unique_id) == "tk_royal_standard"
    p.on_command(player, SimpleNamespace(name="capesadmin"), ["panel"])
    assert "permission" in player.messages[-1]


@pytest.mark.parametrize("args", [(), ("wardrobe",), ("menu",), ("category",), ("catalogue",),
                                  ("catalog",), ("search",), ("search", "crest")])
def test_unbound_api_never_falls_back_to_forms(p, args):
    assert p.invoke(*args)
    assert len(p.player.messages) == 1 and "unavailable" in p.player.messages[0]
    p._select.assert_not_called()


def test_catalogue_is_complete_and_preview_never_equips(p):
    token = p.start()
    player, _, data = p.present.call_args.args
    assert player == p.player
    assert data.equipped == "kingdom_crest"
    assert len(data.entries) == 300
    assert [c.id for c in data.entries] == list(p.capes)
    for entry in data.entries:
        assert entry.rgba == p.capes[entry.id].pixels.rgba
        assert len(entry.rgba) == 4 * entry.width * entry.height
    assert p.wardrobe.close(player, token)
    assert not p.wardrobe.select(player, token, "oni_shadow")
    p._select.assert_not_called()


def test_binding_filter_and_one_use(p):
    unbind = p.wardrobe.bind(p.present)
    assert p.invoke("search", "kingdom_crest")
    player, token, data = p.present.call_args.args
    assert [c.id for c in data.entries] == ["kingdom_crest"]
    assert not p.wardrobe.select(Player("other"), token, "kingdom_crest")
    assert not p.wardrobe.select(player, token + "x", "kingdom_crest")
    assert p.wardrobe.select(player, token, "kingdom_crest")
    assert not p.wardrobe.select(player, token, "kingdom_crest")
    p._select.assert_called_once_with(player, "kingdom_crest")
    unbind()
    assert not p.wardrobe.bound


def test_hidden_from_this_player(p):
    p.blocked.add("kingdom_crest")
    p.capes["oni_shadow"] = replace(p.capes["oni_shadow"], enabled=False)
    data = p.wardrobe.catalogue(p.player)
    assert data.equipped is None and len(data.entries) == 298
    assert not {"kingdom_crest", "oni_shadow"}.intersection(c.id for c in data.entries)


@pytest.mark.parametrize("change", ["denied", "disabled", "removed", "replaced", "permission",
                                   "reopen", "expired", "shutdown", "quit", "protocol", "filtered"])
def test_revalidate(p, change):
    key = "oni_shadow"
    if change == "filtered":
        p.wardrobe.bind(p.present)
        p.invoke("search", "kingdom_crest")
        token = p.present.call_args.args[1]
    else:
        token = p.start()
    if change == "denied":
        p.blocked.add(key)
    elif change == "disabled":
        p.capes[key] = replace(p.capes[key], enabled=False)
    elif change == "removed":
        del p.capes[key]
    elif change == "replaced":
        p.capes[key] = replace(p.capes[key], pixels=p.capes["kingdom_crest"].pixels)
    elif change == "permission":
        p.player.allowed = False
    elif change == "reopen":
        p.invoke()
    elif change == "expired":
        p.now = 120
    elif change == "shutdown":
        p.wardrobe.stop()
    elif change == "quit":
        p.wardrobe.invalidate(p.player)
    elif change == "protocol":
        p._protocol = 2225
    assert not p.wardrobe.select(p.player, token, key)
    p._select.assert_not_called()


def test_unusable_presenter_drops_session(p):
    p.present.side_effect = RuntimeError("test")
    token = p.start()
    p.logger.error.assert_called_once()
    assert not p.wardrobe.select(p.player, token, "oni_shadow")
    assert "unavailable" in p.player.messages[-1]


def test_registration_is_unique_and_old_unbind_cannot_stop_a_new_binding(p):
    unbind = p.wardrobe.bind(p.present)
    with pytest.raises(RuntimeError):
        p.wardrobe.bind(p.present)
    unbind()
    p.wardrobe.bind(p.present)
    unbind()
    assert p.wardrobe.bound
