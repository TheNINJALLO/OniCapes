"""Bounded readers for the Bedrock 2193 appearance wire format."""
from __future__ import annotations
import struct
import uuid

MAX_PACKET_BYTES = 8 * 1024 * 1024
MAX_FIELD_BYTES = 2 * 1024 * 1024


class DecodeError(ValueError):
    """Malformed or unsupported appearance payload. Never send a partial rewrite."""


class Reader:
    def __init__(self, data: bytes):
        if len(data) > MAX_PACKET_BYTES:
            raise DecodeError("appearance packet exceeds 8 MiB safety limit")
        self.data = data
        self.pos = 0

    def take(self, size: int) -> bytes:
        if size < 0 or size > len(self.data) - self.pos:
            raise DecodeError(f"truncated field at byte {self.pos}; requested {size} bytes")
        start = self.pos
        self.pos += size
        return self.data[start:self.pos]

    def u8(self) -> int:
        return self.take(1)[0]

    def boolean(self) -> bool:
        value = self.u8()
        if value not in (0, 1):
            raise DecodeError(f"invalid boolean at byte {self.pos - 1}")
        return bool(value)

    def u32(self) -> int:
        return struct.unpack("<I", self.take(4))[0]

    def varuint(self, bits: int = 32) -> int:
        value = 0
        start = self.pos
        for shift in range(0, bits, 7):
            byte = self.u8()
            value |= (byte & 127) << shift
            if value >= 1 << bits:
                raise DecodeError(f"varuint{bits} overflow at byte {start}")
            if not byte & 128:
                return value
        raise DecodeError(f"unterminated varuint{bits} at byte {start}")

    def count(self, maximum: int, label: str) -> int:
        count = self.varuint()
        if count > maximum:
            raise DecodeError(f"{label} count exceeds {maximum}")
        return count

    def blob(self, maximum: int = MAX_FIELD_BYTES) -> bytes:
        length = self.varuint()
        if length > maximum:
            raise DecodeError(f"field size exceeds {maximum} bytes at byte {self.pos}")
        return self.take(length)

    def text(self, maximum: int = MAX_FIELD_BYTES) -> str:
        try:
            return self.blob(maximum).decode("utf-8")
        except UnicodeDecodeError as exc:
            raise DecodeError(f"invalid UTF-8 near byte {self.pos}") from exc

    def finish(self) -> None:
        if self.pos != len(self.data):
            raise DecodeError(f"unexpected {len(self.data) - self.pos} trailing bytes")


def varuint(value: int, bits: int = 32) -> bytes:
    if not isinstance(value, int) or not 0 <= value < (1 << bits):
        raise ValueError(f"value outside uint{bits}")
    result = bytearray()
    while value >= 128:
        result.append((value & 127) | 128)
        value >>= 7
    result.append(value)
    return bytes(result)


def blob(value: bytes) -> bytes:
    return varuint(len(value)) + value


def text(value: str) -> bytes:
    return blob(value.encode("utf-8"))


def uuid_to_wire(value: str | uuid.UUID) -> bytes:
    raw = uuid.UUID(str(value)).bytes
    # Bedrock uses two little-endian uint64s, NOT UUID.bytes_le.
    return raw[:8][::-1] + raw[8:][::-1]


def uuid_from_wire(raw: bytes) -> str:
    if len(raw) != 16:
        raise DecodeError("UUID must contain 16 bytes")
    return str(uuid.UUID(bytes=raw[:8][::-1] + raw[8:][::-1]))
