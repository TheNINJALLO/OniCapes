"""Extract the two template faces without altering wearable cape pixels.

Pure Python; no runtime Pillow dependency. Coordinates match the bundled creator
kit. The labels Outer/Inner refer to the kit's Face A/Face B, not a promise about
how every Marketplace geometry maps a cape.
"""
from __future__ import annotations

FACE_REGIONS = {"outer": (1, 1, 10, 16), "inner": (12, 1, 10, 16)}
FACE_REVISION = 1


def face_rgba(rgba: bytes, face: str) -> bytes:
    """Return a top-to-bottom 10x16 RGBA crop, preserving alpha and orientation."""
    if not isinstance(rgba, (bytes, bytearray)) or len(rgba) != 64 * 32 * 4:
        raise ValueError("A cape must contain exactly 64x32 RGBA pixels")
    if face not in FACE_REGIONS:
        raise ValueError("Unknown cape face")
    x, y, width, height = FACE_REGIONS[face]
    return b"".join(rgba[((y + row) * 64 + x) * 4:
                         ((y + row) * 64 + x + width) * 4]
                    for row in range(height))
