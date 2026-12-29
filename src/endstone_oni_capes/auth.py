"""Local staff accounts, revocable sessions and one-time bootstrap credentials.

No Minecraft password collection. Staff accounts are independent of game OP.
Use HTTPS at the reverse proxy. Password hashes are PBKDF2-SHA256 with individual
salts, 600,000 iterations; session keys are random and stored hashed in memory.
"""
from __future__ import annotations

from collections import OrderedDict
from copy import deepcopy
from hashlib import pbkdf2_hmac, sha256
import hmac
import os
from pathlib import Path
import re
import secrets
from threading import RLock
import time

from .storage import atomic_json, read_json

ITERATIONS = 600000
TTL = 8 * 3600


def username(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{2,39}", value):
        raise ValueError("Staff usernames need 3-40 letters, digits, dots, underscores or hyphens")
    return value.lower()


def password_hash(value):
    if not isinstance(value, str) or not 12 <= len(value) <= 128 or len(value.encode()) > 512:
        raise ValueError("Use a password or passphrase of 12-128 characters")
    salt = secrets.token_hex(16)
    digest = pbkdf2_hmac("sha256", value.encode(), bytes.fromhex(salt), ITERATIONS).hex()
    return {"salt": salt, "digest": digest, "iterations": ITERATIONS}


def verify(value, record):
    if not isinstance(value, str) or len(value) > 128 or len(value.encode()) > 512:
        return False
    result = pbkdf2_hmac("sha256", value.encode(), bytes.fromhex(record["salt"]), record["iterations"])
    return hmac.compare_digest(result.hex(), record["digest"])


def private_json(path, value):
    # New files are private from creation, not only after the write finishes.
    if not path.exists():
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        os.close(fd)
    atomic_json(path, value)
    try:
        path.chmod(0o600)
    except OSError:
        pass


class StaffAuth:
    def __init__(self, root):
        self.root = Path(root)
        self.path = self.root / "staff-accounts.json"
        self.lock = RLock()
        self.sessions = OrderedDict()
        self.attempts = OrderedDict()
        self.dummy = {"salt": "0" * 32, "digest": "0" * 64, "iterations": ITERATIONS}
        if self.path.is_symlink():
            raise ValueError("staff-accounts.json cannot be a symlink")
        if not self.path.exists():
            pw = secrets.token_urlsafe(24)
            data = {"version": 1, "users": {"admin": {**password_hash(pw), "role": "owner", "disabled": False, "must_change": True}}}
            # If startup is interrupted, never silently reset an existing account.
            self._credential_file("admin", pw)
            private_json(self.path, data)
        data = read_json(self.path, 131072)
        if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("users"), dict):
            raise ValueError("Invalid staff-accounts.json; existing accounts were not reset")
        if not 1 <= len(data["users"]) <= 64:
            raise ValueError("Staff accounts must contain 1-64 users")
        for name, record in data["users"].items():
            if username(name) != name or not isinstance(record, dict):
                raise ValueError("Invalid staff account")
            if record.get("role") not in ("owner", "admin") or type(record.get("disabled")) is not bool or type(record.get("must_change")) is not bool:
                raise ValueError("Invalid staff role/status")
            if record.get("iterations") != ITERATIONS or not re.fullmatch(r"[0-9a-f]{32}", record.get("salt", "")) or not re.fullmatch(r"[0-9a-f]{64}", record.get("digest", "")):
                raise ValueError("Invalid staff password hash")
        self.data = data

    def _credential_file(self, name, password):
        path = self.root / "admin-login.txt"
        if path.is_symlink():
            raise ValueError("admin-login.txt cannot be a symlink")
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write("TK CAPES STAFF LOGIN (PRIVATE)\nOpen /admin on your configured cape website.\n"
                         f"Username: {name}\nTemporary password: {password}\n"
                         "A password change is required before administration. Never send this file to players.\n")

    def _save(self, data):
        private_json(self.path, data)
        self.data = data

    def _rate(self, key):
        now = time.monotonic()
        with self.lock:
            begin, count = self.attempts.get(key, (now, 0))
            if now - begin >= 60:
                begin, count = now, 0
            self.attempts[key] = (begin, count + 1)
            self.attempts.move_to_end(key)
            while len(self.attempts) > 512:
                self.attempts.popitem(last=False)
            return count < (60 if key == "global" else 10)

    def login(self, name, password, ip):
        if not self._rate("global") or not self._rate("ip:" + ip):
            raise PermissionError("Too many sign-in attempts; retry in a minute")
        try:
            name = username(name)
        except ValueError:
            name = "invalid-user"
        with self.lock:
            record = deepcopy(self.data["users"].get(name))
        # KDF runs outside the lock and is bounded by HTTP worker count + login rate.
        good = verify(password, record or self.dummy)
        if not good or not record or record["disabled"]:
            raise PermissionError("Incorrect staff username or password")
        with self.lock:
            # A concurrent reset/disable must prevent a stale password login.
            if self.data["users"].get(name) != record:
                raise PermissionError("Account changed; sign in again")
            token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(24)
            now = time.monotonic()
            self.sessions = OrderedDict((k,v) for k,v in self.sessions.items() if v["expires"] > now)
            self.sessions[sha256(token.encode()).hexdigest()] = {"user": name, "csrf": csrf, "expires": now + TTL}
            while len(self.sessions) > 64:
                self.sessions.popitem(last=False)
            return token, self.session(token)

    def session(self, token):
        if not isinstance(token, str) or not 32 <= len(token) <= 100:
            return None
        key = sha256(token.encode()).hexdigest()
        with self.lock:
            s = self.sessions.get(key)
            if not s or s["expires"] <= time.monotonic():
                self.sessions.pop(key, None)
                return None
            record = self.data["users"].get(s["user"])
            if not record or record["disabled"]:
                self.sessions.pop(key, None)
                return None
            return {"username": s["user"], "csrf": s["csrf"], "role": record["role"], "must_change": record["must_change"]}

    def logout(self, token):
        with self.lock:
            self.sessions.pop(sha256(token.encode()).hexdigest(), None)

    def _invalidate(self, name):
        self.sessions = OrderedDict((k,v) for k,v in self.sessions.items() if v["user"] != name)

    def change_password(self, name, old, new):
        name = username(name)
        if old == new:
            raise ValueError("Choose a different password")
        with self.lock:
            record = deepcopy(self.data["users"].get(name))
        if not record or not verify(old, record):
            raise PermissionError("The current password was not correct")
        updated = password_hash(new)
        with self.lock:
            if self.data["users"].get(name) != record:
                raise PermissionError("Account changed; sign in again")
            data = deepcopy(self.data)
            data["users"][name].update(updated, must_change=False)
            self._save(data)
            self._invalidate(name)
            credential = self.root / "admin-login.txt"
            if credential.exists() and not credential.is_symlink() and f"Username: {name}\n" in credential.read_text():
                credential.unlink()

    def users(self):
        with self.lock:
            return {k:{f:v[f] for f in ("role", "disabled", "must_change")} for k,v in self.data["users"].items()}

    def create(self, name, role="admin"):
        name = username(name)
        if role not in ("admin", "owner"):
            raise ValueError("Role must be admin or owner")
        pw = secrets.token_urlsafe(24)
        record = {**password_hash(pw), "role": role, "disabled": False, "must_change": True}
        with self.lock:
            if name in self.data["users"] or len(self.data["users"]) >= 64:
                raise ValueError("Username exists or account capacity reached")
            data = deepcopy(self.data)
            data["users"][name] = record
            self._save(data)
        return {"username": name, "temporary_password": pw}

    def disable(self, name, disabled):
        name = username(name)
        if type(disabled) is not bool:
            raise ValueError("disabled must be boolean")
        with self.lock:
            if name not in self.data["users"]:
                raise ValueError("Unknown staff account")
            data = deepcopy(self.data)
            data["users"][name]["disabled"] = disabled
            if not any(v["role"] == "owner" and not v["disabled"] for v in data["users"].values()):
                raise ValueError("Cannot disable the last owner")
            self._save(data)
            self._invalidate(name)

    def reset(self, name, *, to_file=False):
        name = username(name)
        pw = secrets.token_urlsafe(24)
        new_hash = password_hash(pw)
        with self.lock:
            if name not in self.data["users"]:
                raise ValueError("Unknown staff account")
            data = deepcopy(self.data)
            data["users"][name].update(new_hash, must_change=True)
            if to_file:
                self._credential_file(name, pw)
            self._save(data)
            self._invalidate(name)
        return {"username": name, "temporary_password": pw}
