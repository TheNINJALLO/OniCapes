"""Additive, backed-up catalogue upgrades. Never writes player preferences.

v0.3 adds the TK/community collection. Existing v0.2 configuration remains
byte-identical. Direct v0.1 upgrades retain v0.2's one-time persona enablement;
subsequent operator opt-outs remain respected.
"""
from __future__ import annotations
from importlib.resources import files
import json
from pathlib import Path
from .storage import atomic_json, read_json

BUNDLED_REVISION = 5
BACKUP_SUFFIX = ".pre-0.5.0"


def _backup(path: Path) -> None:
    target = path.with_name(path.stem + BACKUP_SUFFIX + path.suffix)
    if not target.exists():
        with target.open("xb") as stream:
            stream.write(path.read_bytes())


def install_and_migrate(root: Path, defaults: dict) -> list[str]:
    root.mkdir(parents=True, exist_ok=True)
    texture_root = root / "capes"
    texture_root.mkdir(exist_ok=True)
    bundled = files("endstone_oni_capes").joinpath("assets")
    builtin = json.loads(bundled.joinpath("catalogue.json").read_text(encoding="utf-8"))
    config_path, catalogue_path = root / "config.json", root / "catalogue.json"
    messages = []
    config = read_json(config_path, 65536) if config_path.exists() else None
    catalogue = read_json(catalogue_path, 4 * 1024 * 1024) if catalogue_path.exists() else None
    # Validate metadata before writing any operator JSON or copying textures.
    if config is not None and not isinstance(config, dict):
        raise ValueError("config.json must contain an object; not modified")
    if catalogue is not None and (not isinstance(catalogue, dict) or catalogue.get("version") != 1 or
                                  not isinstance(catalogue.get("capes"), list) or
                                  any(not isinstance(c, dict) or not isinstance(c.get("id"), str)
                                      for c in catalogue["capes"])):
        raise ValueError("invalid catalogue.json; not modified")
    if config is not None:
        unknown = config.keys() - defaults.keys()
        if unknown:
            raise ValueError("unknown config keys: " + ", ".join(sorted(unknown)))
        version = config.get("config_version", 1)
        if type(version) is not int or version not in (1, 2):
            raise ValueError("unsupported config_version; not modified")
    revision = catalogue.get("bundled_revision", 1) if catalogue is not None else BUNDLED_REVISION
    if type(revision) is not int or not 1 <= revision <= BUNDLED_REVISION:
        raise ValueError("unsupported bundled_revision; not modified")
    additions = []
    if catalogue is not None and revision < BUNDLED_REVISION:
        existing = {entry["id"] for entry in catalogue["capes"]}
        # Add only collections newer than the installed revision. Do not resurrect
        # old entries an operator deleted, or overwrite customized matching IDs.
        additions = [entry for entry in builtin["capes"]
                     if revision < entry.get("collection", 1) <= BUNDLED_REVISION
                     and entry["id"] not in existing]
        if len(catalogue["capes"]) + len(additions) > 2048:
            raise ValueError("adding bundled capes would exceed catalogue limit; not modified")
    # Install missing textures before the catalogue begins referencing them.
    for texture in bundled.joinpath("capes").iterdir():
        target = texture_root / texture.name
        if texture.name.endswith(".png") and not target.exists():
            target.write_bytes(texture.read_bytes())
    if catalogue is None:
        atomic_json(catalogue_path, builtin)
    elif revision < BUNDLED_REVISION:
        _backup(catalogue_path)
        atomic_json(catalogue_path, catalogue | {"bundled_revision": BUNDLED_REVISION,
                    "capes": catalogue["capes"] + additions})
        messages.append(f"Added {len(additions)} bundled capes (including holiday/season designs); "
                        "existing entries/textures retained. Catalogue backed up before v0.5.0.")
    if config is None:
        atomic_json(config_path, defaults)
    elif config.get("config_version", 1) == 1:
        _backup(config_path)
        upgraded = defaults | config | {"config_version": 2, "allow_persona_skins": True}
        atomic_json(config_path, upgraded)
        messages.append("Migrated v0.1 config: Character Creator processing enabled; old config backed up.")
    return messages
