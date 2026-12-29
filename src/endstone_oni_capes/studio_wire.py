"""Bedrock 2259 private scene payloads, excluding the game packet header."""
from __future__ import annotations
from struct import pack
from .binary import DecodeError, Reader, text, uuid_to_wire, varuint


HUD_PARTS = frozenset(range(13)) - {3}  # Preserve touch controls.
MOVEMENT = 4


def signed(n: int, bits=32):
    return varuint((n << 1) ^ (n >> (bits - 1)), bits)


def position(pos):
    return b''.join(signed(n) for n in pos)


def update(pos, runtime_id):
    return position(pos) + varuint(runtime_id & 0xffffffff) + b'\x03\x00'


def _nbt(key, value):
    if type(value) is dict:
        return b'\x0a' + text(key) + b''.join(_nbt(k, v) for k, v in value.items()) + b'\0'
    if type(value) is str:
        return b'\x08' + text(key) + text(value)
    if type(value) is float:
        return b'\x05' + text(key) + pack('<f', value)
    if key == 'map_uuid':
        return b'\x04' + text(key) + signed(value, 64)
    if key == 'Damage':
        return b'\x02' + text(key) + pack('<h', value)
    if key in ('Count', 'isMovable', 'map_display_players'):
        return b'\x01' + text(key) + bytes([value])
    return b'\x03' + text(key) + signed(value)


def frame(pos, map_id):
    x, y, z = pos
    return position(pos) + _nbt('', {
        'id': 'GlowItemFrame', 'x': x, 'y': y, 'z': z, 'isMovable': 0,
        'ItemRotation': 0., 'ItemDropChance': 0.,
        'Item': {'Name': 'minecraft:filled_map', 'Count': 1, 'Damage': 0,
                 'tag': {'map_uuid': map_id, 'map_name_index': 0, 'map_display_players': 0}}})


def search_sign(pos):
    x, y, z = pos
    return position(pos) + _nbt('', {
        'id': 'Sign', 'x': x, 'y': y, 'z': z, 'isMovable': 0,
        'FrontText': {'Text': ''}, 'BackText': {'Text': ''}})


def sign_text(raw, pos):
    """Bounded network-little-endian NBT subset emitted by the 2259 sign editor."""
    if len(raw) > 8192:
        raise DecodeError('Oversize sign update')
    r = Reader(raw)
    header = position(pos) + b'\x0a\x00'
    if r.take(len(header)) != header:
        raise DecodeError('Wrong sign location or root')

    def compound(depth):
        out = {}
        for _ in range(48):
            kind = r.u8()
            if not kind:
                return out
            name = r.text(64)
            if name in out:
                raise DecodeError('Duplicate sign field')
            if kind == 1:
                value = r.u8()
            elif kind in (3, 4):
                n = r.varuint(32 if kind == 3 else 64)
                value = (n >> 1) ^ -(n & 1)
            elif kind == 8:
                value = r.text(2048)
            elif kind == 10 and depth == 0:
                value = compound(depth+1)
            else:
                raise DecodeError('Unsupported sign field')
            out[name] = value
        raise DecodeError('Too many sign fields')

    root = compound(0)
    r.finish()
    front = root.get('FrontText')
    if (root.get('id') != 'Sign' or tuple(root.get(k) for k in 'xyz') != pos
            or not isinstance(front, dict) or not isinstance(front.get('Text'), str)):
        raise DecodeError('Invalid sign update')
    return ' '.join(front['Text'].splitlines()).strip()


def map_data(map_id, dim, pixels, *, x=0, y=0, w=128, h=128, create=False):
    """A new map needs a creation ID. Later rectangles use RGBA in scan order."""
    if not (0 <= x < x+w <= 128 and 0 <= y < y+h <= 128 and len(pixels) == w*h*4):
        raise ValueError("Invalid map rectangle")
    key = signed(map_id, 64)
    return (key + bytes([dim, 1]) + position((0, 0, 0))
            + (b'\1\1' + key if create else b'\0')
            + b'\1\0\0\0' + b''.join(b'\1' + signed(n) for n in (w, h, x, y))
            + b'\1' + varuint(w*h) + pixels)


def camera_presets(raw):
    r = Reader(raw)
    result = {}
    for index in range(r.count(1024, 'preset')):
        name = r.text(512)
        r.text(512)
        for n in (4, 4, 4, 4, 4, 4, 1, 8, 8, 1, 4, 8, 12, 4, 4, 4, 1, 1):
            if r.boolean():
                r.take(n)
        if r.boolean():
            if r.boolean():
                r.text(512)
            for n in (1, 8, 4):
                if r.boolean():
                    r.take(n)
        if r.boolean():
            r.u8()
        r.boolean()
        if r.boolean():
            r.take(8)
        result[name] = index
    r.finish()
    return result


def fov(clear=False):
    return bytes(5) + b'\1' + pack('<ff', 65., 0.) + text('linear') + bytes([clear]) + bytes(3)


def camera(preset, pos, pitch=0., yaw=0.):
    return (b'\1' + pack('<I', preset) + b'\0\1' + pack('<3f', *pos)
            + b'\1' + pack('<ff', pitch, yaw) + bytes(5) + bytes(8))


def camera_clear():
    return b'\0\1\1' + bytes(7)


def hud(hide, parts=HUD_PARTS):
    return varuint(len(parts)) + b''.join(signed(i) for i in sorted(parts)) + signed(0 if hide else 1)


def hud_state(raw):
    r = Reader(raw)
    parts = {r.varuint() for _ in range(r.count(32, 'HUD elements'))}
    state = r.varuint()
    r.finish()
    if state not in (0, 2) or any(i & 1 for i in parts):
        raise DecodeError("Unknown HUD change")
    return state == 0, {i // 2 for i in parts} if parts else set(HUD_PARTS)


def input_flags(raw):
    """Read only the 2259 header and flag list. Never modify movement packets."""
    r = Reader(raw)
    r.take(32)
    flags = {r.varuint() for _ in range(r.count(66, 'input flags'))}
    if any(flag & 1 or flag > 130 for flag in flags):
        raise DecodeError("Invalid input flag")
    mode = r.varuint()
    r.take(2 + 8)  # play mode, interaction model and rotation
    return {flag // 2 for flag in flags}, mode


def add_skin(ident, actor, skin):
    return (b'\1\1\0' + uuid_to_wire(ident) + signed(actor, 64) + text('') * 4
            + pack('<i', -1) + skin + bytes(7))


def remove_skin(ident):
    return b'\1\0\1' + uuid_to_wire(ident)


def add_model(ident, actor, pos, yaw=0., scale=1.):
    # Empty held item, no linked entities or vehicle, no player privileges.
    empty_item = bytes(8)
    meta = b'\1\x26\3\3' + pack('<f', scale)
    abilities = pack('<qBBBHIIfff', actor, 0, 0, 1, 1, 0, 0, .05, 1., .1)
    return (uuid_to_wire(ident) + text('') + varuint(actor, 64) + text('')
            + pack('<9f', *pos, 0., 0., 0., 0., yaw, yaw) + empty_item
            + signed(0) + meta + bytes(2) + abilities + bytes(3) + pack('<i', -1))


def move_model(actor, pos, yaw):
    return (varuint(actor, 64) + pack('<6f', *pos, 0., yaw, yaw)
            + b'\x00\x01\x00\x00\x00')
