"""Byte-preserving cape patcher for Bedrock protocols 2193, 2225 and 2259.

The codec is intentionally version-specific. It is NOT the old pre-26.40 codec.
References and the exact fields altered are documented in docs/PROTOCOL.md.
"""
from __future__ import annotations
from dataclasses import dataclass
from hashlib import sha256
import struct
from .binary import Reader, DecodeError, blob, text, varuint, uuid_from_wire, uuid_to_wire

PROTOCOL = 2193
SUPPORTED_CODECS = (2193, 2225, 2259)

def require_codec(protocol: int) -> None:
    if type(protocol) is not int or protocol not in SUPPORTED_CODECS:
        raise DecodeError("unsupported appearance codec")
PLAYER_LIST = 63
PLAYER_SKIN = 93
OWN_SKIN_PREFIX = "OniCapes_"
MAX_SKIN_BYTES = 2 * 1024 * 1024


@dataclass(frozen=True)
class PatchOptions:
    override_appearance: bool = True
    clear_profile_hash: bool = True
    trusted_skin: str = "preserve"
    allow_persona_skins: bool = True
    preserve_asset_skin_ids: bool = True
    persona_cape_piece_mode: str = "preserve"
    # Low-level callers opt in; the plugin enables this through load_settings.
    repair_asset_capes: bool = False


@dataclass(frozen=True)
class CapePixels:
    id: str
    rgba: bytes
    digest: str
    width: int = 64
    height: int = 32


@dataclass(frozen=True)
class Skin:
    raw: bytes
    spans: dict[str, tuple[int, int]]
    skin_id: str
    persona: bool
    width: int
    height: int
    full_id: str
    premium: bool
    protocol: int = PROTOCOL

    @property
    def kind(self) -> str:
        return "Character Creator" if self.persona else ("Marketplace/asset skin" if self.premium else "classic/custom")

    def field(self, name: str) -> bytes:
        start, stop = self.spans[name]
        return self.raw[start:stop]

    @property
    def is_ours(self) -> bool:
        return self.skin_id.startswith(OWN_SKIN_PREFIX) or self.full_id.startswith(OWN_SKIN_PREFIX)

    def replace(self, replacements: dict[str, bytes]) -> bytes:
        if not replacements.keys() <= self.spans.keys():
            raise ValueError("unknown serialized-skin field")
        chunks = []
        previous = 0
        for name, (start, stop) in sorted(self.spans.items(), key=lambda item: item[1][0]):
            if name in replacements:
                chunks += [self.raw[previous:start], replacements[name]]
                previous = stop
        chunks.append(self.raw[previous:])
        return b"".join(chunks)

    def with_cape(self, cape: CapePixels | None, options: PatchOptions) -> bytes:
        # None here explicitly means hide the cape. Restoration uses .raw unchanged.
        if self.is_ours:
            raise DecodeError("refusing to use an overridden skin as the original")
        if self.persona and not options.allow_persona_skins:
            raise DecodeError("Character Creator skin is disabled in the test configuration")
        if (not self.width or not self.height) and not (self.persona or self.premium):
            raise DecodeError("non-asset skin has no raster image")
        if options.persona_cape_piece_mode not in ("preserve", "remove"):
            raise ValueError("persona_cape_piece_mode must be preserve or remove")
        if cape is None:
            cape_image = struct.pack("<II", 0, 0) + blob(b"")
            cape_id = ""
            cape_tag = "hidden"
        else:
            if (cape.width, cape.height) != (64, 32) or len(cape.rgba) != 64 * 32 * 4:
                raise ValueError("cape must be a 64x32 RGBA texture")
            cape_image = struct.pack("<II", cape.width, cape.height) + blob(cape.rgba)
            cape_id = f"onicapes:{cape.id}:{cape.digest[:20]}"
            cape_tag = cape.digest[:20]
        # Modes must not share a FullID: otherwise a client can reuse a cached
        # result when switching between preserved pieces and cape-only handling.
        mode_tag = sha256(repr(options).encode("utf-8")).hexdigest()[:8]
        identity = OWN_SKIN_PREFIX + sha256(self.raw).hexdigest()[:20] + "_" + cape_tag + "_" + mode_tag
        changes = {
            "cape_image": cape_image,
            "cape_id": text(cape_id),
            "full_id": text(identity),
            "persona_cape": b"\x00",
        }
        # Asset-backed skins can use their original ID to resolve outfit/model data.
        # Keep that key; FullID and CapeID still change for our cape cache identity.
        from .asset_skin import refresh_asset_identity
        if (not (options.preserve_asset_skin_ids and (self.persona or self.premium)) or
                refresh_asset_identity(self, options)):
            changes["id"] = text(identity)
        if options.persona_cape_piece_mode == "remove":
            pieces, removed = without_cape_pieces(self.field("persona_pieces"))
            if removed:
                changes["persona_pieces"] = pieces
                changes["tints"] = without_cape_tints(self.field("tints"))
        if cape is not None and options.repair_asset_capes:
            from .asset_skin import needs_asset_repair, add_missing_cape_binding
            if needs_asset_repair(self):
                patch = add_missing_cape_binding(self)
                if patch is not None:
                    changes["resource_patch"] = patch
        if options.override_appearance:
            changes["override"] = b"\x01"
        if options.clear_profile_hash:
            changes["profile_hash"] = text("")
        if options.trusted_skin != "preserve":
            if options.trusted_skin not in ("true", "false"):
                raise ValueError("trusted_skin must be preserve, true, or false")
            changes["trusted"] = text(options.trusted_skin.title())
        result = self.replace(changes)
        # A replacement must itself pass the complete codec before any network send.
        validate = Reader(result)
        read_skin(validate, protocol=self.protocol)
        validate.finish()
        return result



def without_cape_pieces(raw: bytes) -> tuple[bytes, int]:
    """Remove only PieceType.Capes (25). Preserve every other piece verbatim."""
    r = Reader(raw)
    kept = []
    removed = 0
    for _ in range(r.count(256, "persona piece")):
        start = r.pos
        r.text(8192)
        kind = r.u32()
        r.take(16)
        r.boolean()
        r.text(8192)
        if kind == 25:
            removed += 1
        else:
            kept.append(raw[start:r.pos])
    r.finish()
    return (varuint(len(kept)) + b"".join(kept), removed) if removed else (raw, 0)


def without_cape_tints(raw: bytes) -> bytes:
    """Discard only known cape tint labels, never hair/body/clothes colors."""
    r = Reader(raw)
    kept = []
    for _ in range(r.count(256, "persona tint")):
        start = r.pos
        kind = r.text(4096)
        r.take(16)
        if kind not in ("capes", "cape", "persona_capes", "persona_cape"):
            kept.append(raw[start:r.pos])
    r.finish()
    return varuint(len(kept)) + b"".join(kept)


def _image(r: Reader) -> tuple[int, int]:
    width, height = r.u32(), r.u32()
    if width > 1024 or height > 1024:
        raise DecodeError("skin image dimensions exceed safety limit")
    pixels = r.blob()
    if len(pixels) != width * height * 4:
        raise DecodeError("RGBA image dimensions do not match byte length")
    return width, height


def read_skin(r: Reader, *, protocol: int = PROTOCOL) -> Skin:
    require_codec(protocol)
    origin = r.pos
    spans: dict[str, tuple[int, int]] = {}

    def field(name, read):
        start = r.pos
        value = read()
        spans[name] = (start - origin, r.pos - origin)
        if r.pos - origin > MAX_SKIN_BYTES:
            raise DecodeError("serialized skin exceeds 2 MiB safety limit")
        return value

    skin_id = field("id", lambda: r.text(4096))
    if protocol == 2193:
        field("playfab_id", lambda: r.text(4096))
    field("resource_patch", r.text)
    width, height = field("skin_image", lambda: _image(r))

    def animations():
        for _ in range(r.count(128, "animation")):
            _image(r)
            if r.varuint() > 16:
                raise DecodeError("unsupported animation texture type")
            r.take(4)  # frame count float; retain its exact bits
            if r.varuint() > 16:
                raise DecodeError("unsupported animation expression")
    field("animations", animations)
    field("cape_image", lambda: _image(r))
    field("geometry", r.text)
    field("engine_version", lambda: r.text(4096))
    field("animation_data", r.text)
    field("cape_id", lambda: r.text(4096))
    full_id = field("full_id", lambda: r.text(8192))
    arm = field("arm_size", r.u8)
    if arm not in (0, 1):
        raise DecodeError("unsupported arm-size enum")
    field("skin_color", lambda: r.take(4))

    def pieces():
        for _ in range(r.count(256, "persona piece")):
            r.text(8192)
            r.u32()
            r.take(16)
            r.boolean()
            r.text(8192)
    field("persona_pieces", pieces)

    def tints():
        for _ in range(r.count(256, "persona tint")):
            r.text(4096)
            r.take(16)  # exactly four packed colors in the 2193 codec
    field("tints", tints)
    premium = field("premium", r.boolean)
    persona = field("persona", r.boolean)
    field("persona_cape", r.boolean)
    field("primary_user", r.boolean)
    field("override", r.boolean)
    trusted = field("trusted", lambda: r.text(32))
    if trusted.lower() not in ("unset", "false", "true"):
        raise DecodeError("unsupported trusted-skin representation")
    field("profile_hash", lambda: r.text(8192))
    return Skin(r.data[origin:r.pos], spans, skin_id, persona, width, height, full_id, premium, protocol)


@dataclass(frozen=True)
class SkinPacket:
    uuid: str
    skin: Skin
    prefix: bytes
    suffix: bytes

    def encode(self, replacement: bytes | None = None) -> bytes:
        return self.prefix + (self.skin.raw if replacement is None else replacement) + self.suffix


def parse_skin_packet(payload: bytes, *, protocol: int = PROTOCOL) -> SkinPacket:
    require_codec(protocol)
    r = Reader(payload)
    prefix = r.take(16)
    who = uuid_from_wire(prefix)
    skin = read_skin(r, protocol=protocol)
    tail = r.pos
    r.text(8192)
    r.text(8192)
    r.finish()
    return SkinPacket(who, skin, prefix, payload[tail:])


def make_skin_packet(who: str, skin: bytes, *, names: bool = False,
                     old_skin_name: str = "") -> bytes:
    # Asset updates identify the same resource key as the serialized SkinID.
    # Native forwarded packets retain their own names through SkinPacket.encode.
    new_skin_name = Reader(skin).text(4096) if names else ""
    return uuid_to_wire(who) + skin + text(new_skin_name) + text(old_skin_name if names else "")


@dataclass(frozen=True)
class ListEntry:
    uuid: str
    skin: Skin | None
    prefix: bytes
    suffix: bytes
    name: str = ""
    xuid: str = ""

    @property
    def is_add(self) -> bool:
        return self.skin is not None

    def encode(self, replacement: bytes | None = None) -> bytes:
        skin = b"" if self.skin is None else self.skin.raw
        return self.prefix + (skin if replacement is None else replacement) + self.suffix


@dataclass(frozen=True)
class ListPacket:
    prefix: bytes
    entries: tuple[ListEntry, ...]

    def encode(self, replacements: dict[str, bytes] | None = None) -> bytes:
        replacements = replacements or {}
        return self.prefix + b"".join(e.encode(replacements.get(e.uuid)) for e in self.entries)


def parse_list_packet(payload: bytes, *, protocol: int = PROTOCOL) -> ListPacket:
    require_codec(protocol)
    r = Reader(payload)
    count = r.count(1024, "player-list entry")
    prefix = payload[:r.pos]
    entries = []
    for _ in range(count):
        start = r.pos
        variant = r.varuint()
        action = r.u8()
        if variant not in (0, 1) or action not in (0, 1):
            raise DecodeError("unknown player-list variant/action")
        if protocol in (2225, 2259) and variant == 0 and action != 1:
            raise DecodeError("invalid player-list remove action")
        if variant == 1 and action != 0:
            raise DecodeError("invalid player-list add action")
        who = uuid_from_wire(r.take(16))
        if variant == 0:
            entries.append(ListEntry(who, None, payload[start:r.pos], b""))
            continue
        r.varuint(64)  # signed actor ID, zigzag representation retained verbatim
        name = r.text(4096)
        xuid = r.text(128)
        if protocol in (2225, 2259):
            r.text(4096)  # server-verified PlayFab ID, preserved in entry prefix
        r.text(4096)  # platform chat ID
        r.take(4)  # build platform enum
        skin_start = r.pos
        skin = read_skin(r, protocol=protocol)
        suffix_start = r.pos
        r.boolean()  # teacher
        r.boolean()  # host
        r.boolean()  # subclient
        r.take(4)  # packed locator/UI color
        entries.append(ListEntry(who, skin, payload[start:skin_start], payload[suffix_start:r.pos], name, xuid))
    r.finish()
    return ListPacket(prefix, tuple(entries))


def make_list_update(template: ListEntry, skin: bytes) -> bytes:
    if not template.is_add:
        raise ValueError("cannot build an add update from a removal")
    return varuint(1) + template.encode(skin)
