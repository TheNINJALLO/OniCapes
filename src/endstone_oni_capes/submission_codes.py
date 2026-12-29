"""Human-typable one-use upload codes, never admin credentials.

Eight independent CSPRNG symbols; omit 0, 1, I, L, O. Display punctuation and
letter case carry no entropy. Identity is held server-side, not encoded in a code.
"""
from __future__ import annotations
import secrets
from hashlib import sha256

ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
LENGTH = 8
TTL_SECONDS = 3600
MAX_ACTIVE = 256


def generate() -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(LENGTH))


def normalize(value: str) -> str:
    if not isinstance(value, str) or not value.isascii() or len(value) > 32:
        raise PermissionError("Enter your 8-character /capes submit code.")
    value = value.replace("-", "").replace(" ", "").strip().upper()
    if len(value) != LENGTH or any(ch not in ALPHABET for ch in value):
        raise PermissionError("Enter your 8-character /capes submit code.")
    return value


def digest(value: str) -> str:
    return sha256(normalize(value).encode("ascii")).hexdigest()


def display(value: str) -> str:
    value = normalize(value)
    return value[:4] + "-" + value[4:]
