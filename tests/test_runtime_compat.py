"""Verify the wardrobe's exact release target and its fail-closed diagnostics."""
from types import SimpleNamespace

import pytest

from endstone_oni_capes.cape_status import runtime_blocker
from endstone_oni_capes.runtime_compat import runtime_info, select_codec


@pytest.mark.parametrize("minecraft", ["26.71", "1.26.71.1"])
def test_wardrobe_on_supported_server(tmp_path, minecraft):
    server = SimpleNamespace(version="0.11.19", minecraft_version=minecraft, protocol_version=2259)
    codec = select_codec(tmp_path, server.protocol_version, server)
    assert codec == 2259
    info = runtime_info(server, selected_codec=codec)
    assert info["target_endstone"] == "0.11.19"
    assert info["target_minecraft"] == "1.26.71.1"
    assert info["packet_gate"] and info["selected_codec"] == 2259
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("version, minecraft, protocol", [
    ("0.11.18", "26.71", 2259),
    ("0.11.20", "26.71", 2259),
    ("0.11.19", "26.70", 2259),
    ("0.11.19", "26.71", 2260),
])
def test_incompatible_server_blocks_packet_writes(tmp_path, version, minecraft, protocol):
    server = SimpleNamespace(version=version, minecraft_version=minecraft, protocol_version=protocol)
    assert select_codec(tmp_path, protocol, server) is None
    info = runtime_info(server)
    assert not info["packet_gate"] and info["selected_codec"] is None
    assert not list(tmp_path.iterdir())


def test_status_reports_current_requirements():
    plugin = SimpleNamespace(_running=True, _ready=True, _protocol_ok=False, _protocol=2259)
    blocker = runtime_blocker(plugin)
    assert blocker.code == "protocol_mismatch"
    assert "Endstone 0.11.19" in blocker.message
    assert "1.26.71.1" in blocker.message and "protocol 2259" in blocker.message
