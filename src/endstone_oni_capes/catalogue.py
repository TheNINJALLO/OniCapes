"""Validated editable catalogue and settings."""
from __future__ import annotations
from dataclasses import dataclass
from hashlib import sha256
from importlib.resources import files
from pathlib import Path
import re
from .png import load_png
from .protocol import CapePixels, PatchOptions
from .storage import atomic_json, read_json

DEFAULT_CONFIG = {
    "config_version": 2,
    "enabled": True,
    "selection_cooldown_seconds": 3.0,
    "allow_persona_skins": True,
    "preserve_asset_skin_ids": True,
    "repair_asset_capes": True,
    "persona_cape_piece_mode": "preserve",
    "override_appearance": True,
    "clear_profile_hash": True,
    "trusted_skin": "preserve",
    "self_update_mode": "player_list_then_skin",
    "use_preview_pack": False,
    "max_cached_players": 128,
    "max_cache_mebibytes": 32,
    "send_recipients_per_tick": 8,
    "max_pending_pairs": 4096,
    "join_hint": False,
    "asset_refresh_delays_ticks": [10, 40],
}


@dataclass(frozen=True)
class Cape:
    id: str
    name: str
    description: str
    category: str
    enabled: bool
    permission: str
    pixels: CapePixels
    access: str = "public"
    groups: tuple[str, ...] = ()
    visible: bool = True
    author: str = ""


def install_defaults(root: Path) -> list[str]:
    from .migration import install_and_migrate
    return install_and_migrate(root, DEFAULT_CONFIG)


def load_settings(root: Path) -> dict:
    supplied = read_json(root / "config.json", 65536)
    if not isinstance(supplied, dict):
        raise ValueError("config.json must contain an object")
    unknown = supplied.keys() - DEFAULT_CONFIG.keys()
    if unknown:
        raise ValueError("unknown config keys: " + ", ".join(sorted(unknown)))
    result = DEFAULT_CONFIG | supplied
    if type(result["config_version"]) is not int or result["config_version"] != 2:
        raise ValueError("config_version must be 2; restart once to migrate v0.1 settings")
    if result["persona_cape_piece_mode"] not in ("preserve", "remove"):
        raise ValueError("persona_cape_piece_mode must be preserve or remove")
    delays = result["asset_refresh_delays_ticks"]
    if not isinstance(delays, list) or len(delays) > 3 or any(type(x) is not int or not 2 <= x <= 100 for x in delays):
        raise ValueError("asset_refresh_delays_ticks must be a list of up to 3 integers between 2 and 100")
    for key in ("repair_asset_capes", "preserve_asset_skin_ids", "enabled", "allow_persona_skins", "override_appearance", "clear_profile_hash", "use_preview_pack", "join_hint"):
        if type(result[key]) is not bool:
            raise ValueError(f"{key} must be true or false")
    for key, low, high in (("max_cached_players", 16, 1024), ("max_cache_mebibytes", 8, 256),
                           ("send_recipients_per_tick", 1, 64), ("max_pending_pairs", 64, 65536)):
        if type(result[key]) is not int or not low <= result[key] <= high:
            raise ValueError(f"{key} must be an integer between {low} and {high}")
    cooldown = result["selection_cooldown_seconds"]
    if isinstance(cooldown, bool) or not isinstance(cooldown, (float, int)) or not 1 <= cooldown <= 60:
        raise ValueError("selection_cooldown_seconds must be between 1 and 60")
    if result["trusted_skin"] not in ("preserve", "true", "false"):
        raise ValueError("trusted_skin must be preserve, true, or false")
    if result["self_update_mode"] not in ("player_list_then_skin", "player_list", "skin_only"):
        raise ValueError("unknown self_update_mode")
    return result


def patch_options(settings: dict) -> PatchOptions:
    return PatchOptions(**{key: settings[key] for key in (
        "override_appearance", "clear_profile_hash", "trusted_skin", "allow_persona_skins",
        "preserve_asset_skin_ids", "persona_cape_piece_mode", "repair_asset_capes")})


def load_catalogue(root: Path) -> dict[str, Cape]:
    data = read_json(root / "catalogue.json", 4 * 1024 * 1024)
    return parse_catalogue(root, data)


def parse_catalogue(root: Path, data: dict, overrides: dict[str, bytes] | None = None) -> dict[str, Cape]:
    """Validate an entire candidate before replacing live state or operator files."""
    if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("capes"), list):
        raise ValueError("catalogue.json requires version 1 and a capes array")
    if not 1 <= len(data["capes"]) <= 2048:
        raise ValueError("catalogue must contain between 1 and 2048 entries")
    result = {}
    texture_root = (root / "capes").resolve()
    for entry in data["capes"]:
        if not isinstance(entry, dict):
            raise ValueError("catalogue entry must be an object")
        ident = entry.get("id")
        if not isinstance(ident, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_]{0,47}", ident):
            raise ValueError("cape IDs use 1-48 lowercase letters, digits and underscores")
        if ident in result or ident in ("none", "original", "off", "hide", "random", "list", "status", "refresh", "menu", "reset", "set", "compat", "compatibility", "catalog", "catalogue", "submit", "inbox", "category", "search"):
            raise ValueError("duplicate or reserved cape ID: " + ident)
        for key, limit in (("name", 80), ("description", 400), ("category", 60), ("permission", 160)):
            value = entry.get(key, "" if key == "permission" else None)
            if not isinstance(value, str) or len(value) > limit or any(ord(c) < 32 for c in value):
                raise ValueError(f"invalid {key} for {ident}")
        enabled = entry.get("enabled", True)
        if type(enabled) is not bool:
            raise ValueError(f"enabled must be boolean for {ident}")
        path = (texture_root / (ident + ".png")).resolve()
        if path.parent != texture_root:
            raise ValueError("cape texture path escapes its directory")
        access = entry.get("access", "public")
        groups = entry.get("groups", [])
        visible = entry.get("visible", True)
        author = entry.get("author", "")
        if access not in ("public", "restricted"):
            raise ValueError(f"access must be public or restricted for {ident}")
        if not isinstance(groups, list) or len(groups) > 32 or any(
            not isinstance(g, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_]{0,47}", g) for g in groups):
            raise ValueError(f"invalid access groups for {ident}")
        if type(visible) is not bool:
            raise ValueError(f"visible must be boolean for {ident}")
        if not isinstance(author, str) or len(author) > 80 or any(ord(c) < 32 or c == "§" for c in author):
            raise ValueError(f"invalid author for {ident}")
        rgba = overrides[ident] if overrides is not None and ident in overrides else load_png(path)
        if not isinstance(rgba, bytes) or len(rgba) != 64 * 32 * 4:
            raise ValueError("invalid decoded cape pixels")
        pixels = CapePixels(ident, rgba, sha256(rgba).hexdigest())
        result[ident] = Cape(ident, entry["name"], entry["description"], entry["category"], enabled,
                             entry.get("permission", ""), pixels, access, tuple(groups), visible, author)
    return result
