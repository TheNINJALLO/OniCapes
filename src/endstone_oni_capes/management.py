"""Bounded, authenticated management operations, independent of Endstone.

No worker thread touches players or the appearance engine. All managed mutations
are serialized here. The main-thread bridge observes revision changes. Keep
catalogue.json editable, but refuse to overwrite external edits until reloaded.
"""
from __future__ import annotations
from . import submission_codes, designs, progression

import base64
from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
from importlib.resources import files
import json
import os
from pathlib import Path
import re
import secrets
from threading import RLock
import time
from uuid import UUID

from .access_profile import BASE_GROUP, base_ids, known_base_members, validate_assignments
from .catalogue import Cape, load_catalogue, parse_catalogue
from .png import decode_png, encode_png
from .storage import atomic_json, read_json

ID = re.compile(r"[a-z0-9][a-z0-9_]{0,47}\Z")
MAX_PENDING = 128
MAX_PER_PLAYER = 3
MAX_HISTORY = 2048
MAX_PLAYERS = 10000
MAX_AUDIT = 500


class Conflict(ValueError):
    """Stale UI revision or an external edit needs to be reconciled."""


def valid_id(value: str) -> str:
    if not isinstance(value, str) or not ID.fullmatch(value):
        raise ValueError("IDs need 1-48 lowercase letters, digits or underscores")
    return value


def identity(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("invalid player identity")
    if re.fullmatch(r"xuid:[0-9]{1,20}", value):
        return value
    if value.startswith("uuid:"):
        try:
            return "uuid:" + str(UUID(value[5:]))
        except ValueError:
            pass
    raise ValueError("use xuid:<numeric XUID>, uuid:<UUID>, or an exact previously seen name")


def text(value, limit=80, *, empty=False):
    if not isinstance(value, str) or len(value) > limit or (not empty and not value.strip()):
        raise ValueError(f"text must contain {'0' if empty else '1'}-{limit} characters")
    if any(ord(c) < 32 or c == "§" or 0x202A <= ord(c) <= 0x202E or 0x2066 <= ord(c) <= 0x2069 for c in value):
        raise ValueError("control/formatting characters are not permitted")
    return value.strip()


def _new_state():
    return {"version": 1, "players": {}, "grants": {}, "denies": {},
            "groups": {g: {"name": n, "members": []} for g, n in (
                ("tk", "The Kingdom"), ("exiled", "Exiled"),
                ("dominion", "Dominion"), ("midgard", "Midgard"))},
            "submissions": {}, "audit": [], "notifications": {}, "designs": {}}


def validate_state(state):
    if not isinstance(state, dict) or state.get("version") != 1 or set(state) != set(_new_state()):
        raise ValueError("invalid management.json schema; file was not reset")
    for key in ("players", "grants", "denies", "groups", "submissions", "notifications"):
        if not isinstance(state[key], dict):
            raise ValueError("invalid management collection: " + key)
    if len(state["notifications"]) > 20000:
        raise ValueError("notification inbox capacity exceeded; archive delivered notices")
    for nid, note in state["notifications"].items():
        valid_id(nid)
        if not isinstance(note, dict) or set(note) != {"identity", "message", "delivered"}:
            raise ValueError("invalid notification record")
        identity(note["identity"])
        text(note["message"], 650)
        if type(note["delivered"]) is not bool:
            raise ValueError("invalid notification delivery status")
    if len(state["players"]) > MAX_PLAYERS or len(state["groups"]) > 64:
        raise ValueError("management capacity exceeded")
    for key, record in state["players"].items():
        identity(key)
        if not isinstance(record, dict) or set(record) != {"name"}:
            raise ValueError("invalid player directory record")
        text(record["name"])
    for kind in ("grants", "denies"):
        if len(state[kind]) > MAX_PLAYERS:
            raise ValueError("too many entitlement records")
        for who, capes in state[kind].items():
            identity(who)
            if not isinstance(capes, list) or len(capes) > 2048 or len(set(capes)) != len(capes):
                raise ValueError("invalid per-player cape list")
            for cape in capes:
                valid_id(cape)
    for gid, group in state["groups"].items():
        valid_id(gid)
        if not isinstance(group, dict):
            raise ValueError("invalid group")
        fields = {"name", "members"}
        if gid == BASE_GROUP and "excluded" in group:
            fields.add("excluded")
        if set(group) != fields:
            raise ValueError("invalid group")
        text(group["name"])
        members = group["members"]
        if not isinstance(members, list) or len(members) > MAX_PLAYERS or len(set(members)) != len(members):
            raise ValueError("invalid group membership")
        for member in members:
            identity(member)
        if "excluded" in group:
            excluded = group["excluded"]
            if not isinstance(excluded, list) or len(excluded) > MAX_PLAYERS:
                raise ValueError("invalid base access exceptions")
            for who in excluded:
                identity(who)
            if len(set(excluded)) != len(excluded) or set(members).intersection(excluded):
                raise ValueError("invalid base access exceptions")
    if len(state["submissions"]) > MAX_HISTORY:
        raise ValueError("too many retained submissions")
    pending = 0
    for sid, sub in state["submissions"].items():
        valid_id(sid)
        if not isinstance(sub, dict) or sub.get("status") not in ("pending", "approved", "rejected"):
            raise ValueError("invalid submission")
        if not re.fullmatch(r"[0-9a-f]{64}", sub.get("sha256", "")):
            raise ValueError("invalid submission hash")
        for k, size in (("name",80), ("description",400), ("author",80), ("note",400)):
            text(sub.get(k, ""), size, empty=True)
        if sub.get("identity"):
            identity(sub["identity"])
        valid_id(sub.get("cape_id", "invalid"))
        if sub["status"] == "pending":
            pending += 1
    designs.validate_slots(state, identity, text)
    if pending > MAX_PENDING:
        raise ValueError("pending queue capacity exceeded")
    if not isinstance(state["audit"], list) or len(state["audit"]) > MAX_AUDIT:
        raise ValueError("invalid audit log")


class CatalogueManager:
    def __init__(self, root: Path, *, enable_progression=False):
        self.root = Path(root)
        self.lock = RLock()
        self.revision = 0
        self._links = {}
        self.progress = None
        self._tickets = {}  # Hash only, memory only; a restart invalidates codes.
        (self.root / "incoming").mkdir(exist_ok=True)
        (self.root / "submissions").mkdir(exist_ok=True)
        self.state_path = self.root / "management.json"
        if not self.state_path.exists():
            atomic_json(self.state_path, _new_state())
        self.reload()
        if enable_progression or (self.root / "progression.json").exists():
            self.progress = progression.Progress(self.root, self.lock, identity)

    def reload(self):
        with self.lock:
            data = read_json(self.root / "catalogue.json", 4 * 1024 * 1024)
            capes = parse_catalogue(self.root, data)
            state = read_json(self.state_path, 32 * 1024 * 1024)
            config = progression.settings(self.root) if self.progress else None
            if isinstance(state, dict) and "designs" not in state:
                state["designs"] = {}
            if isinstance(state, dict) and "notifications" not in state:
                # Additive schema extension, backed up before changing prior state.
                backup = self.root / "management.pre-0.5.0.json"
                if not backup.exists():
                    backup.write_bytes(self.state_path.read_bytes())
                state["notifications"] = {}
                validate_state(state)
                atomic_json(self.state_path, state)
            validate_state(state)
            validate_assignments(data, state)
            owners, private = designs.load_designs(state, capes)
            if config:
                self.progress.configure(config)
            self.owners, self.designs = owners, private
            self.data, self.capes, self.state = data, capes, state
            self._catalogue_hash = sha256((self.root / "catalogue.json").read_bytes()).digest()
            self._state_hash = sha256(self.state_path.read_bytes()).digest()
            self.revision += 1

    def version(self):
        with self.lock:
            return self.revision

    def live_capes(self):
        with self.lock:
            return dict(self.capes)

    def wearables(self):
        with self.lock:
            return self.capes | self.designs

    def _check_external(self):
        if sha256((self.root / "catalogue.json").read_bytes()).digest() != self._catalogue_hash:
            raise Conflict("catalogue.json changed externally; use /capesadmin reload first")
        if sha256(self.state_path.read_bytes()).digest() != self._state_hash:
            raise Conflict("management.json changed externally; use /capesadmin reload first")

    def _commit(self, state):
        validate_state(state)
        if len(json.dumps(state, indent=2, ensure_ascii=False).encode()) >= 32 * 1024 * 1024:
            raise ValueError("management storage full; purge reviewed submissions")
        atomic_json(self.state_path, state)
        self.state = state
        self._state_hash = sha256(self.state_path.read_bytes()).digest()
        self.revision += 1

    @staticmethod
    def _audit(state, actor, action, detail):
        state["audit"].append({"at": datetime.now(timezone.utc).isoformat(),
                               "actor": text(actor, 100), "action": action, "detail": detail})
        state["audit"] = state["audit"][-MAX_AUDIT:]

    def _catalogue_commit(self, data, capes):
        # Retain exactly one pre-management snapshot, including operator customizations.
        backup = self.root / "catalogue.pre-0.4.0.json"
        if not backup.exists():
            with backup.open("xb") as stream:
                stream.write((self.root / "catalogue.json").read_bytes())
        atomic_json(self.root / "catalogue.json", data)
        self.data, self.capes = data, capes
        self._catalogue_hash = sha256((self.root / "catalogue.json").read_bytes()).digest()
        self.revision += 1

    def remember(self, who, name):
        who, name = identity(who), text(name)
        with self.lock:
            if self.state["players"].get(who, {}).get("name") == name:
                return
            self._check_external()
            state = deepcopy(self.state)
            if who not in state["players"] and len(state["players"]) >= MAX_PLAYERS:
                raise ValueError("player directory is full")
            state["players"][who] = {"name": name}
            self._commit(state)

    def resolve(self, name):
        with self.lock:
            if isinstance(name, str) and (name.startswith("xuid:") or name.startswith("uuid:")):
                return identity(name)
            name = text(name)
            matches = [k for k,v in self.state["players"].items() if v["name"].casefold() == name.casefold()]
            if len(matches) != 1:
                raise ValueError("name is unknown or ambiguous; use the verified XUID or UUID")
            return matches[0]

    def allowed(self, who, cape: Cape, has_permission, *, operator_base: bool = False):
        with self.lock:
            if not cape.enabled or cape.id in self.state["denies"].get(who, ()):
                return False
            if cape.id in self.owners:
                return self.owners[cape.id] == who
            # Default access follows the validated base group on existing and
            # fresh servers. A label, a prefix or a reused ID is never enough.
            if operator_base or BASE_GROUP in cape.groups:
                if getattr(self, "_base_revision", None) != self.revision:
                    self._base_ids = base_ids(self.data, self.state)
                    group = self.state["groups"].get(BASE_GROUP, {})
                    self._base_excluded = frozenset(group.get("excluded", ()))
                    self._base_revision = self.revision
                if cape.id in self._base_ids and (operator_base or (
                        who not in self._base_excluded and
                        (not self.progress or self.progress.allowed(who, cape.id)))):
                    return True
            if cape.id in self.state["grants"].get(who, ()):
                return True
            if any(who in self.state["groups"].get(g, {}).get("members", ())
                   for g in cape.groups if g != BASE_GROUP):
                return True
            if cape.permission:
                return bool(has_permission(cape.permission))
            return cape.access == "public"

    def can_preview(self, who, cape):
        """Previewable rewards are visible, linked and enabled. No selection authority."""
        with self.lock:
            if not self.progress or not cape.visible or not cape.enabled or BASE_GROUP not in cape.groups:
                return False
            self.allowed(who, cape, lambda _: False)
            return (cape.id in getattr(self, "_base_ids", ()) and who not in self._base_excluded
                    and cape.id not in self.state["denies"].get(who, ()))

    def ticket(self, who, slot=1):
        who = identity(who)
        now = time.monotonic()
        with self.lock:
            if self.progress and self.progress.dirty:
                self.progress.flush(force=True)
            if self.progress and (type(slot) is not int or not 1 <= slot <= self.progress.count(who)):
                raise ValueError("Invalid design slot")
            live = {k:v for k,v in self._tickets.items() if v[1] > now}
            self._links = {k:v for k,v in self._links.items() if v[1] > now and v[0] != who}
            if sum(v[0] != who for v in live.values()) >= submission_codes.MAX_ACTIVE:
                raise ValueError("submission-code capacity reached; try later")
            # Check collisions against EVERY live code before replacing the owner's
            # old one. Even a repeat RNG value must not alias two players' uploads.
            for _ in range(32):
                token = submission_codes.generate()
                key = submission_codes.digest(token)
                if key not in live:
                    break
            else:
                raise ValueError("Could not generate a unique code. Please try again.")
            self._tickets = {k:v for k,v in live.items() if v[0] != who}
            self._tickets[key] = (who, now + submission_codes.TTL_SECONDS, slot)
            return submission_codes.display(token)

    def link_creator(self, token):
        with self.lock:
            if not self.progress:
                raise ValueError("Creator slots unavailable")
            key = submission_codes.digest(token)
            item = self._tickets.get(key)
            if not item or item[1] <= time.monotonic():
                raise PermissionError("Code invalid or expired. Open Create a cape for a new code.")
            now = time.monotonic()
            self._links = {k:v for k,v in self._links.items() if v[1] > now}
            if len(self._links) >= submission_codes.MAX_ACTIVE:
                raise ValueError("Too many active editor sessions. Please retry later.")
            slots = designs.slot_info(self, item[0], artwork=True)
            secret = secrets.token_urlsafe(32)
            self._links[sha256(secret.encode()).digest()] = item
            del self._tickets[key]
            return {"session": secret, "selected": item[2], "slots": slots,
                    "seconds": self.progress.status(item[0])["seconds"]}

    def submit_linked(self, secret, slot, metadata, png):
        with self.lock:
            key = sha256(secret.encode()).digest()
            item = self._links.get(key)
            if not item or item[1] <= time.monotonic():
                raise PermissionError("Link expired. Save a PNG and get a new code in the wardrobe.")
            sid = self._submit(metadata, png, item[0], "player:" + item[0], slot=slot)
            del self._links[key]
            return sid

    def submit_player(self, token, metadata, png):
        digest = submission_codes.digest(token)
        with self.lock:
            item = self._tickets.get(digest)
            if not item or item[1] <= time.monotonic():
                raise PermissionError("submission code is invalid or expired; obtain a new /capes submit code")
            sid = self._submit(metadata, png, item[0], "player:" + item[0], slot=item[2] if self.progress else None)
            self._tickets.pop(digest, None)  # Consume only after a successful durable submission.
            return sid

    def _submit(self, metadata, png, who, actor, *, slot=None):
        if actor.startswith("player:") and self.progress:
            designs.check_slot(self, who, slot)
        if not isinstance(metadata, dict) or set(metadata) - {"name", "description", "author"}:
            raise ValueError("submission metadata only permits name, description and author")
        self._check_external()
        name = text(metadata.get("name"))
        description = text(metadata.get("description", ""), 400, empty=True)
        author = text(metadata.get("author", ""), 80, empty=True)
        rgba = decode_png(png)
        if not any(rgba[i] for i in range(3, len(rgba), 4)):
            raise ValueError("the cape is completely transparent")
        canonical = encode_png(rgba)
        state = deepcopy(self.state)
        pending = [s for s in state["submissions"].values() if s["status"] == "pending"]
        if len(pending) >= MAX_PENDING:
            raise ValueError("approval queue is full")
        if who and sum(s["identity"] == who for s in pending) >= MAX_PER_PLAYER:
            raise ValueError("this player already has 3 pending submissions")
        if len(state["submissions"]) >= MAX_HISTORY:
            raise ValueError("submission history is full; an admin must purge reviewed submissions")
        sid = "s_" + secrets.token_hex(12)
        target = self.root / "submissions" / (sid + ".png")
        with target.open("xb") as stream:
            stream.write(canonical)
        state["submissions"][sid] = {"name": name, "description": description, "author": author,
             "identity": who, "status": "pending", "sha256": sha256(canonical).hexdigest(),
             "created": datetime.now(timezone.utc).isoformat(), "cape_id": "unpublished", "note": ""}
        if slot is not None:
            state["submissions"][sid]["slot"] = slot
        self._audit(state, actor, "submit", sid)
        try:
            self._commit(state)
        except Exception:
            target.unlink(missing_ok=True)
            raise
        return sid

    def _read_submission(self, sid):
        valid_id(sid)
        sub = self.state["submissions"].get(sid)
        if not sub:
            raise ValueError("unknown submission")
        target = (self.root / "submissions" / (sid + ".png"))
        if target.is_symlink() or target.stat().st_size > 262144:
            raise ValueError("unsafe submission texture")
        raw = target.read_bytes()
        if sha256(raw).hexdigest() != sub["sha256"]:
            raise Conflict("submission pixels changed since upload; submit them again for review")
        decode_png(raw)
        return raw

    def _check_groups(self, groups):
        if not isinstance(groups, list) or any(g not in self.state["groups"] for g in groups):
            raise ValueError("create the selected access groups before assigning them")

    def act(self, op, payload, actor="backend-admin", expected=None):
        """Closed command API. No arbitrary filesystem, shell, or server commands."""
        if not isinstance(payload, dict):
            raise ValueError("action data must be an object")
        text(actor, 100)
        with self.lock:
            if expected is not None and (type(expected) is not int or expected != self.revision):
                raise Conflict("the catalogue changed; refresh before saving")
            self._check_external()
            state = deepcopy(self.state)
            detail, result = "", {}
            if op == "progress_award":
                who = self.resolve(payload.get("player"))
                key = valid_id(payload.get("track"))
                goal = payload.get("goal", 0)
                if not self.progress:
                    raise ValueError("Progression unavailable")
                result = self.progress.award(who, key, goal)
                detail = f"{who} {key} {goal}"
            elif op == "cape_update":
                ident = valid_id(payload.get("id"))
                if ident not in self.capes:
                    raise ValueError("unknown cape")
                allowed = {"name", "description", "category", "enabled", "permission", "access", "groups", "visible", "author"}
                changes = payload.get("changes")
                if not isinstance(changes, dict) or set(changes) - allowed:
                    raise ValueError("invalid catalogue changes")
                if "groups" in changes:
                    self._check_groups(changes["groups"])
                for key in ("name", "description", "category", "permission", "author"):
                    if key in changes:
                        text(changes[key], 400 if key == "description" else 160 if key == "permission" else 60 if key == "category" else 80,
                             empty=key in ("description", "permission", "author"))
                data = deepcopy(self.data)
                for entry in data["capes"]:
                    if entry["id"] == ident:
                        entry.update(changes)
                validate_assignments(data, state)
                capes = parse_catalogue(self.root, data, {k:c.pixels.rgba for k,c in self.capes.items()})
                self._audit(state, actor, op, ident)
                self._commit(state)  # An audit of an attempted change is safe if a later catalogue write fails.
                self._catalogue_commit(data, capes)
                return {"id": ident}
            elif op in ("grant", "revoke", "deny", "undeny"):
                who = self.resolve(payload.get("player"))
                ident = valid_id(payload.get("cape"))
                if ident not in self.capes and not (op in ("deny", "undeny") and self.owners.get(ident) == who):
                    raise ValueError("unknown cape")
                key = "denies" if op in ("deny", "undeny") else "grants"
                values = set(state[key].get(who, []))
                if op in ("grant", "deny"):
                    values.add(ident)
                else:
                    values.discard(ident)
                if values:
                    state[key][who] = sorted(values)
                else:
                    state[key].pop(who, None)
                detail = f"{who} {ident}"
            elif op in ("group_create", "group_add", "group_remove"):
                gid = valid_id(payload.get("group"))
                if op == "group_create":
                    if gid in state["groups"]:
                        raise ValueError("group already exists")
                    state["groups"][gid] = {"name": text(payload.get("name", gid)), "members": []}
                    detail = gid
                else:
                    if gid not in state["groups"]:
                        raise ValueError("unknown group")
                    who = self.resolve(payload.get("player"))
                    members = set(state["groups"][gid]["members"])
                    if op == "group_add":
                        members.add(who)
                    else:
                        members.discard(who)
                    if gid == BASE_GROUP:
                        # A staff removal must survive the player's next join.
                        excluded = set(state["groups"][gid].get("excluded", ()))
                        if op == "group_remove":
                            excluded.add(who)
                        else:
                            excluded.discard(who)
                        if excluded:
                            state["groups"][gid]["excluded"] = sorted(excluded)
                        else:
                            state["groups"][gid].pop("excluded", None)
                    state["groups"][gid]["members"] = sorted(members)
                    detail = f"{gid} {who}"
            elif op == "submit_admin":
                png = self._decode_upload(payload.get("png_base64"))
                who = self.resolve(payload["player"]) if payload.get("player") else ""
                return {"submission": self._submit(payload.get("metadata", {}), png, who, actor)}
            elif op == "import":
                # Trusted file-manager path, but never arbitrary path input or auto-publish.
                filename = payload.get("filename")
                if not isinstance(filename, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,100}\.png", filename):
                    raise ValueError("use a simple .png filename inside incoming/")
                path = self.root / "incoming" / filename
                if path.is_symlink() or path.resolve().parent != (self.root / "incoming").resolve() or path.stat().st_size > 262144:
                    raise ValueError("unsafe import path or oversized PNG")
                who = self.resolve(payload["player"]) if payload.get("player") else ""
                return {"submission": self._submit(payload.get("metadata", {"name": path.stem}), path.read_bytes(), who, actor)}
            elif op == "approve":
                sid = valid_id(payload.get("submission"))
                sub = state["submissions"].get(sid)
                if not sub or sub["status"] != "pending":
                    raise ValueError("only pending submissions can be approved")
                if "slot" in sub:
                    if (payload.get("access", "restricted") != "restricted" or payload.get("groups")
                            or payload.get("visible") or payload.get("grant_author", True) is not True):
                        raise ValueError("Private slots may only be approved for their owner.")
                    return designs.approve(self, state, sid, sub, actor)
                ident = valid_id(payload.get("id"))
                if ident in self.owners or ident in self.capes or (self.root / "capes" / (ident + ".png")).exists():
                    raise Conflict("cape ID/texture already exists; choose a new ID (no silent overwrites)")
                raw = self._read_submission(sid)
                entry = {"id": ident, "name": sub["name"], "description": sub["description"],
                         "author": sub["author"], "category": text(payload.get("category", "Community Creations"),60),
                         "enabled": True, "permission": "", "access": payload.get("access", "restricted"),
                         "groups": payload.get("groups", []), "visible": payload.get("visible", True)}
                self._check_groups(entry["groups"])
                if BASE_GROUP in entry["groups"]:
                    raise ValueError("Base access cannot unlock submitted capes; use individual recipients or another group")
                give_author = payload.get("grant_author", bool(sub["identity"]))
                if type(give_author) is not bool:
                    raise ValueError("grant_author must be boolean")
                if give_author and not sub["identity"]:
                    raise ValueError("submission has no verified player; use a manual grant after approval")
                data = deepcopy(self.data)
                data["capes"].append(entry)
                # A reused removed built-in ID becomes permanently custom, even
                # when reviewed submission history is purged later.
                from .access_profile import PROFILE_KEY
                if PROFILE_KEY in data:
                    data[PROFILE_KEY]["cape_ids"] = [key for key in data[PROFILE_KEY]["cape_ids"] if key != ident]
                capes = parse_catalogue(self.root, data, {k:c.pixels.rgba for k,c in self.capes.items()} | {ident: decode_png(raw)})
                # Persist approval *before* publishing. A failed publication remains
                # reviewable as an approved-but-unpublished record; retry via recovery.
                sub.update(status="approved", cape_id=ident, granted_author=give_author, note="Approved by " + actor)
                self._audit(state, actor, "approve", f"{sid} -> {ident}")
                if sub["identity"]:
                    unlocked = give_author or entry["access"] == "public"
                    msg = (f"Your cape '{sub['name']}' was approved. " +
                           (f"Choose it with /capes {ident}." if unlocked else
                            "Staff approval did not include an access grant; ask staff to unlock it.") +
                           " New menu artwork may need a server restart and reconnect.")
                    self._notice(state, sid, sub["identity"], msg)
                if give_author:
                    state["grants"].setdefault(sub["identity"], []).append(ident)
                self._commit(state)
                path = self.root / "capes" / (ident + ".png")
                try:
                    with path.open("xb") as stream:
                        stream.write(raw)
                    self._catalogue_commit(data, capes)
                except Exception:
                    # Recover a failed synchronous publish so the admin can retry.
                    # If disk is full even for rollback, the durable approved record
                    # and audit remain, never an unreviewed auto-publication.
                    path.unlink(missing_ok=True)
                    rollback = deepcopy(self.state)
                    rollback["notifications"].pop(sid, None)
                    rollback["submissions"][sid].update(status="pending", cape_id="unpublished", note="Publication failed; review and retry")
                    if give_author:
                        rollback["grants"][sub["identity"]].remove(ident)
                    self._commit(rollback)
                    raise
                return {"id": ident, "submission": sid}
            elif op == "recover_publication":
                # Explicit recovery after a process crash between the two durable
                # approval writes. Never publish automatically or delete an
                # unrelated texture. Published capes cannot use this operation.
                sid = valid_id(payload.get("submission"))
                sub = state["submissions"].get(sid)
                if not sub or "slot" in sub or sub["status"] != "approved":
                    raise ValueError("only approved but unpublished submissions can be recovered")
                ident = valid_id(sub["cape_id"])
                if ident in self.capes:
                    raise Conflict("this cape is already published; recovery is not applicable")
                raw = self._read_submission(sid)
                path = self.root / "capes" / (ident + ".png")
                if path.is_symlink():
                    raise Conflict("recovery will not remove a symlink")
                if path.exists():
                    if path.stat().st_size > 262144 or sha256(path.read_bytes()).digest() != sha256(raw).digest():
                        raise Conflict("the orphan texture does not match this approval; manual review is required")
                    path.unlink()
                if sub.get("granted_author") and sub["identity"]:
                    grants = state["grants"].get(sub["identity"], [])
                    if ident in grants:
                        grants.remove(ident)
                    if not grants:
                        state["grants"].pop(sub["identity"], None)
                state["notifications"].pop(sid, None)
                sub.update(status="pending", cape_id="unpublished", granted_author=False,
                           note="Recovered interrupted publication; review again before approving")
                detail = sid
            elif op == "reject":
                sid = valid_id(payload.get("submission"))
                sub = state["submissions"].get(sid)
                if not sub or sub["status"] != "pending":
                    raise ValueError("only pending submissions can be rejected")
                sub.update(status="rejected", note=text(payload.get("note", "Not approved"),400))
                if sub["identity"]:
                    self._notice(state, sid, sub["identity"], f"Your cape '{sub['name']}' was not approved: {sub['note']}")
                detail = sid
            elif op == "purge_reviewed":
                if payload.get("confirm") is not True:
                    raise ValueError("explicit confirmation is required")
                reviewed = [sid for sid,sub in state["submissions"].items()
                            if sub["status"] == "rejected" or (sub["status"] == "approved" and (sub["cape_id"] in self.capes or "slot" in sub))]
                for sid in reviewed:
                    state["submissions"].pop(sid)
                self._audit(state, actor, op, str(len(reviewed)))
                self._commit(state)
                for sid in reviewed:
                    (self.root / "submissions" / (sid + ".png")).unlink(missing_ok=True)
                return {"purged": len(reviewed)}
            else:
                raise ValueError("unknown management action")
            self._audit(state, actor, op, detail)
            self._commit(state)
            return result

    @staticmethod
    def _decode_upload(value):
        if not isinstance(value, str) or len(value) > 350000:
            raise ValueError("missing or oversized PNG upload")
        try:
            return base64.b64decode(value, validate=True)
        except (ValueError, TypeError) as exc:
            raise ValueError("invalid base64 PNG") from exc

    def snapshot(self, admin=False):
        with self.lock:
            entries = []
            current_base = base_ids(self.data, self.state)
            for original in self.data["capes"]:
                cape = self.capes[original["id"]]
                if not admin and (not cape.enabled or not cape.visible):
                    continue
                entry = {"id": cape.id, "name": cape.name, "description": cape.description,
                         "base_access": (cape.id in current_base and BASE_GROUP in cape.groups and
                                         (not self.progress or self.progress.allowed("", cape.id))),
                         "category": cape.category, "author": cape.author,
                         "access": "restricted" if cape.access == "restricted" or cape.permission else "public",
                         "enabled": cape.enabled, "visible": cape.visible,
                         "png_base64": base64.b64encode(encode_png(cape.pixels.rgba)).decode()}
                if admin:
                    entry.update(permission=cape.permission, groups=list(cape.groups),
                                 bundled_base=cape.id in current_base)
                entries.append(entry)
            result = {"revision": self.revision, "capes": entries, "server": "The Kingdom / TK"}
            if admin:
                result.update(deepcopy(self.state))
                if self.progress:
                    result["progress"] = {k: self.progress.status(k) for k in self.state["players"]}
                    result["tracks"] = {k: p.title for k, p in progression.PACKS.items() if k in progression.EVENTS}
                if BASE_GROUP in result["groups"]:
                    result["groups"][BASE_GROUP]["members"] = sorted(known_base_members(self.state))
                for sid, sub in result["submissions"].items():
                    try:
                        sub["png_base64"] = base64.b64encode(self._read_submission(sid)).decode()
                    except (OSError, ValueError) as exc:
                        sub["preview_error"] = str(exc)
            return result


    @staticmethod
    def _notice(state, nid, who, message):
        # Delivered records are bounded; unread approvals are never discarded.
        if len(state["notifications"]) >= 10000:
            state["notifications"] = {k:v for k,v in state["notifications"].items() if not v["delivered"]}
        state["notifications"][nid] = {"identity": who, "message": text(message,650), "delivered": False}

    def notices(self, who, *, include_delivered=False):
        with self.lock:
            # Never announce an approval stranded between durable publication writes.
            return [(k, deepcopy(v)) for k,v in self.state["notifications"].items()
                    if v["identity"] == who and (include_delivered or not v["delivered"])
                    and (k not in self.state["submissions"] or
                         self.state["submissions"][k]["status"] != "approved" or
                         self.state["submissions"][k]["cape_id"] in self.capes or
                         self.owners.get(self.state["submissions"][k]["cape_id"]) == who)]

    def acknowledge(self, who, ids):
        with self.lock:
            self._check_external()
            state = deepcopy(self.state)
            changed = False
            for nid in ids:
                note = state["notifications"].get(nid)
                if note and note["identity"] == who and not note["delivered"]:
                    note["delivered"] = True
                    changed = True
            if changed:
                self._commit(state)

    def publication_snapshot(self):
        """Fast immutable worker snapshot, no PNG decoding/encoding under game lock."""
        with self.lock:
            return deepcopy(self.data), dict(self.capes), {
                sid: sub["cape_id"] for sid,sub in self.state["submissions"].items()
                if sub["status"] == "approved" and sub["cape_id"] in self.capes}
