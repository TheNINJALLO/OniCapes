"""Small, bounded PNG reader: no Pillow installation is needed on the server.

Supports 8-bit non-interlaced RGB, RGBA, grayscale, grayscale-alpha and indexed PNG.
Rejects other formats instead of guessing. Decoded texture size must be 64x32.
"""
from __future__ import annotations
from pathlib import Path
import struct
import zlib


class TextureError(ValueError):
    pass


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    return a if pa <= pb and pa <= pc else (b if pb <= pc else c)


def decode_png(data: bytes) -> bytes:
    if len(data) > 262144 or data[:8] != b"\x89PNG\r\n\x1a\n":
        raise TextureError("invalid PNG signature or file exceeds 256 KiB")
    offset = 8
    header = None
    compressed = bytearray()
    palette = b""
    transparency = b""
    ended = False
    while offset < len(data):
        if offset + 12 > len(data):
            raise TextureError("truncated PNG chunk")
        length = struct.unpack_from(">I", data, offset)[0]
        kind = data[offset+4:offset+8]
        stop = offset + 12 + length
        if stop > len(data):
            raise TextureError("PNG chunk extends beyond the file")
        body = data[offset+8:offset+8+length]
        crc = struct.unpack_from(">I", data, offset+8+length)[0]
        if zlib.crc32(kind + body) & 0xffffffff != crc:
            raise TextureError("PNG chunk checksum mismatch")
        if header is None and kind != b"IHDR":
            raise TextureError("PNG must begin with IHDR")
        if kind == b"IHDR":
            if header is not None or length != 13:
                raise TextureError("invalid duplicate/length IHDR")
            header = struct.unpack(">IIBBBBB", body)
        elif kind == b"IDAT":
            compressed.extend(body)
        elif kind == b"PLTE":
            palette = body
        elif kind == b"tRNS":
            transparency = body
        elif kind == b"IEND":
            ended = True
            offset = stop
            break
        elif kind and not (kind[0] & 32):
            raise TextureError("unsupported critical PNG chunk")
        offset = stop
    if not ended or offset != len(data) or header is None:
        raise TextureError("missing IEND or trailing PNG data")
    width, height, depth, color, compression, filtering, interlace = header
    if (width, height) != (64, 32):
        raise TextureError("cape PNG must be exactly 64x32 pixels")
    if depth != 8 or interlace or compression or filtering:
        raise TextureError("export an 8-bit, non-interlaced PNG")
    bpp = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(color)
    if bpp is None:
        raise TextureError("unsupported PNG color type")
    expected = (width * bpp + 1) * height
    try:
        dec = zlib.decompressobj()
        decoded = dec.decompress(bytes(compressed), expected + 1)
    except zlib.error as exc:
        raise TextureError("invalid compressed PNG data") from exc
    if len(decoded) != expected or not dec.eof or dec.unused_data or dec.unconsumed_tail:
        raise TextureError("PNG decompressed length does not match dimensions")
    stride = width * bpp
    previous = bytearray(stride)
    raw = bytearray()
    for row in range(height):
        start = row * (stride + 1)
        mode = decoded[start]
        current = bytearray(decoded[start+1:start+1+stride])
        if mode > 4:
            raise TextureError("unknown PNG row filter")
        for x in range(stride):
            a = current[x-bpp] if x >= bpp else 0
            b = previous[x]
            c = previous[x-bpp] if x >= bpp else 0
            predictor = (0, a, b, (a+b)//2, _paeth(a, b, c))[mode]
            current[x] = (current[x] + predictor) & 255
        raw.extend(current)
        previous = current
    if color == 6:
        return bytes(raw)
    out = bytearray()
    for i in range(0, len(raw), bpp):
        pixel = raw[i:i+bpp]
        if color == 2:
            alpha = 255
            if len(transparency) == 6 and tuple(pixel) == struct.unpack(">HHH", transparency):
                alpha = 0
            out.extend((*pixel, alpha))
        elif color == 0:
            alpha = 0 if len(transparency) == 2 and pixel[0] == int.from_bytes(transparency, "big") else 255
            out.extend((pixel[0], pixel[0], pixel[0], alpha))
        elif color == 4:
            out.extend((pixel[0], pixel[0], pixel[0], pixel[1]))
        else:
            index = pixel[0]
            if len(palette) % 3 or index * 3 + 3 > len(palette):
                raise TextureError("indexed PNG has a missing palette entry")
            alpha = transparency[index] if index < len(transparency) else 255
            out.extend((*palette[index*3:index*3+3], alpha))
    return bytes(out)


def load_png(path: Path) -> bytes:
    if path.stat().st_size > 262144:
        raise TextureError("PNG exceeds 256 KiB")
    return decode_png(path.read_bytes())


def encode_png(rgba: bytes) -> bytes:
    """Canonical 64x32 RGBA PNG. Strips uploaded metadata and ancillary chunks."""
    if not isinstance(rgba, bytes) or len(rgba) != 64 * 32 * 4:
        raise TextureError("expected 8192 RGBA bytes")
    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data +
                struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff))
    scan = b"".join(b"\x00" + rgba[y*256:(y+1)*256] for y in range(32))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 64, 32, 8, 6, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress(scan, 9)) + chunk(b"IEND", b""))
