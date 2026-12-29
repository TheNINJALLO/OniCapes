from importlib.resources import files
import json
from pathlib import Path
from uuid import uuid4

import pytest

from endstone_oni_capes.cape_images import CapeImages, FOLDER, PACK_ID
from endstone_oni_capes.catalogue import load_catalogue


@pytest.fixture
def installed(tmp_path):
    root = tmp_path / "plugins/oni_capes"
    root.mkdir(parents=True)
    world = tmp_path / "worlds/Test"
    world.mkdir(parents=True)
    (tmp_path / "server.properties").write_text("level-name=Test\n")
    index = world / "world_resource_packs.json"
    other = {"pack_id": str(uuid4()), "version": [2, 3, 4]}
    index.write_text(json.dumps([other]))
    foreign = world / "resource_packs/Other/ui/server_form.json"
    foreign.parent.mkdir(parents=True)
    foreign.write_bytes(b'{"foreign":true}')
    target = world / "resource_packs" / FOLDER
    settings = root / "cape-images.json"
    settings.write_text(json.dumps(dict(version=1, server_root=str(tmp_path), wardrobe_ui=True, trace_forms=True)))
    cape = load_catalogue(files("endstone_oni_capes").joinpath("assets"))["oni_shadow"]

    def startup():
        return CapeImages(root, lambda: {cape.id: cape}, start=False)

    assert startup().sync_now()["state"] == "published"
    assert not (target / "ui").exists()
    assert not (target / "ddui").exists()
    # Represent a 0.8.0 pack with the original ownership marker and a changed signature.
    legacy = target / "ui/server_form.json"
    legacy.parent.mkdir()
    legacy.write_bytes(b'{"old":true}')
    marker = target / "tk_cape_images.json"
    doc = json.loads(marker.read_text())
    doc["files"]["ui/server_form.json"] = "unused"
    doc["signature"] = "0" * 64
    marker.write_text(json.dumps(doc))
    return startup, target, settings, other, foreign, index, cape


def test_upgrade_archives_old_override_and_changes_only_owned_pack(installed):
    startup, target, settings, other, foreign, index, cape = installed
    pub = startup()
    assert pub.snapshot()["legacy_ui_at_startup"]
    result = pub.sync_now()
    assert result["restart_required"] and not result["contains_ui_overrides"]
    assert (Path(result["backup"]) / "previous_pack/ui/server_form.json").read_bytes() == b'{"old":true}'
    assert not (target / "ui").exists() and not (target / "ddui").exists()
    assert foreign.read_bytes() == b'{"foreign":true}'
    assert json.loads(index.read_text()) == [other, {"pack_id": PACK_ID, "version": [1, 0, 1]}]
    reloaded = startup()
    assert reloaded.describe(cape)["ready"] and not reloaded.snapshot()["legacy_ui_at_startup"]
    assert not reloaded.sync_now()["changed"]


def test_unknown_ownership_refuses_upgrade(installed):
    startup, target, settings, other, foreign, index, cape = installed
    marker = target / "tk_cape_images.json"
    marker.write_text(json.dumps({**json.loads(marker.read_text()), "owner": "other"}))
    original = index.read_bytes()
    assert startup().sync_now()["state"] == "needs_attention"
    assert index.read_bytes() == original and (target / "ui/server_form.json").exists()


@pytest.mark.parametrize("flag", ["auto_sync", "enabled"])
def test_old_ui_is_reported_if_publishing_is_off(installed, flag):
    startup, target, settings, other, foreign, index, cape = installed
    settings.write_text(json.dumps({**json.loads(settings.read_text()), flag: False}))
    status = startup().snapshot()
    assert status["contains_ui_overrides"] and "pack sync" in status["error"]
