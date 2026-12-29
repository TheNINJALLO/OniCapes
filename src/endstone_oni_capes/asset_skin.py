"""Small, conservative repairs for non-classic cape attachment metadata.

This does not convert a Persona into a classic skin, invent a raster, or alter
body geometry. Persona assets remain client-resolved; actual rendering is not
observable from an Endstone packet-send callback.
"""
from __future__ import annotations

import json
from .binary import Reader, text

# The built-in player render controller reads Geometry.cape. Do not replace an
# existing custom alias: its model may have a deliberately different fit.
VANILLA_CAPE_GEOMETRY = "geometry.cape"
CLASSIC_GEOMETRY = {"geometry.humanoid", "geometry.humanoid.custom",
                    "geometry.humanoid.customSlim", "geometry.humanoid.customslim"}


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("ambiguous duplicate JSON member")
        result[key] = value
    return result


def _read_patch(field: bytes):
    reader = Reader(field)
    content = reader.text(128 * 1024)
    reader.finish()
    if not content:
        return None
    data = json.loads(content, object_pairs_hook=_object,
                      parse_constant=lambda _: (_ for _ in ()).throw(ValueError("non-finite JSON")))
    if not isinstance(data, dict) or not isinstance(data.get("geometry"), dict):
        return None
    return data


def cape_binding_info(skin) -> dict:
    """No asset identifiers, UUIDs, colors, bytes or private piece IDs in output."""
    result = {"patch_readable": False, "cape_binding": False,
              "body_binding": False, "custom_body": False}
    try:
        data = _read_patch(skin.field("resource_patch"))
        if data is None:
            return result
        geometry = data["geometry"]
        body = geometry.get("default")
        result.update(patch_readable=True,
                      cape_binding=isinstance(geometry.get("cape"), str) and bool(geometry["cape"]),
                      body_binding=isinstance(body, str) and bool(body),
                      custom_body=isinstance(body, str) and bool(body) and body not in CLASSIC_GEOMETRY)
    except (ValueError, TypeError, RecursionError, UnicodeError, OverflowError):
        pass
    return result


def needs_asset_repair(skin) -> bool:
    return bool(skin.persona or skin.premium or cape_binding_info(skin)["custom_body"])


def add_missing_cape_binding(skin) -> bytes | None:
    """Return just the changed serialized patch field, or None for no change.

    A malformed/empty/opaque patch is left alone rather than fabricated. Existing
    geometry aliases, including animated faces and custom cape geometry, survive.
    No body/model data or server resource files are substituted.
    """
    try:
        data = _read_patch(skin.field("resource_patch"))
        if data is None:
            return None
        aliases = data["geometry"]
        if not isinstance(aliases.get("default"), str) or not aliases["default"]:
            return None
        if "cape" in aliases and aliases["cape"] not in (None, ""):
            return None
        aliases["cape"] = VANILLA_CAPE_GEOMETRY
        return text(json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False))
    except (ValueError, TypeError, RecursionError, UnicodeError, OverflowError):
        return None


def summary(skin, options) -> dict:
    """Diagnostic facts only; a packet we generated is not a visible cape."""
    info = cape_binding_info(skin)
    repaired = bool(options.repair_asset_capes and needs_asset_repair(skin))
    return info | {"kind": skin.kind, "raster": [skin.width, skin.height],
                   "client_asset_resolution": bool((skin.persona or skin.premium) and
                                                   (not skin.width or not skin.height)),
                   "repair_enabled": repaired,
                   "cape_binding_added": bool(repaired and add_missing_cape_binding(skin) is not None),
                   "cape_piece_policy": options.persona_cape_piece_mode,
                   "asset_id_preserved": bool(options.preserve_asset_skin_ids and
                                              (skin.persona or skin.premium) and
                                              not refresh_asset_identity(skin, options)),
                   "self_contained_cache_refresh": refresh_asset_identity(skin, options),
                   "rendering_verified": False}


def independent_body_resources(skin) -> bool:
    """Whether a non-Persona body can resolve without its Marketplace SkinID.

    This does NOT assert that a Persona's separate pieces have been composited.
    Persona and empty-raster appearances always keep their original asset key.
    """
    if skin.persona or not skin.width or not skin.height:
        return False
    try:
        patch = _read_patch(skin.field("resource_patch"))
        if patch is None:
            return False
        aliases = patch["geometry"]
        name = aliases.get("default")
        if not isinstance(name, str) or not name:
            return False
        required = {value for value in aliases.values() if isinstance(value, str) and value}
        if any(value not in (None, "") and not isinstance(value, str) for value in aliases.values()):
            return False
        required -= CLASSIC_GEOMETRY | {VANILLA_CAPE_GEOMETRY}
        if not required:
            return True
        reader = Reader(skin.field("geometry"))
        data = json.loads(reader.text(), object_pairs_hook=_object)
        reader.finish()
        if not isinstance(data, dict):
            return False
        models = data.get("minecraft:geometry", [])
        if not isinstance(models, list):
            return False
        found = {}
        for model in models:
            if not isinstance(model, dict) or not isinstance(model.get("description"), dict):
                return False
            identifier = model["description"].get("identifier")
            if not isinstance(identifier, str) or identifier in found:
                return False
            found[identifier] = model
        for identifier in required:
            if identifier not in found:
                return False  # An animated face/cape may still need an asset lookup.
            bones = found[identifier].get("bones")
            if not isinstance(bones, list) or not bones or len(bones) > 512:
                return False
            names = {b.get("name") for b in bones if isinstance(b, dict) and isinstance(b.get("name"), str)}
            if len(names) != len(bones):
                return False
            parents = {b["name"]: b.get("parent") for b in bones}
            for bone in names:
                seen = set()
                while bone is not None:
                    if bone in seen or bone not in parents:
                        return False  # Cyclic/inherited/incomplete rigs retain the asset key.
                    seen.add(bone)
                    bone = parents[bone]
            if not any(isinstance(b.get("cubes"), list) and b["cubes"] for b in bones):
                return False  # Name-only placeholders are not complete models.
        return True
    except (ValueError, TypeError, RecursionError, UnicodeError, OverflowError):
        pass
    return False


def refresh_asset_identity(skin, options) -> bool:
    return bool(options.repair_asset_capes and skin.premium and independent_body_resources(skin))
