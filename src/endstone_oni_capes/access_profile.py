"""Default membership for the bundled collection, with staff-managed exceptions."""
from __future__ import annotations

from copy import deepcopy
from importlib.resources import files
from functools import lru_cache
import json
import os
from pathlib import Path

from .catalogue import parse_catalogue

BASE_GROUP = "base_capes"
BASE_NAME = "Base Capes (Bundled Collection)"
PROFILE_KEY = "tk_access_profile"
PROFILE_VERSION = 1


@lru_cache(maxsize=1)
def bundled_ids() -> frozenset[str]:
    """Use shipped IDs, never user-editable categories or collection numbers."""
    data = json.loads(files("endstone_oni_capes").joinpath("assets/catalogue.json").read_text(encoding="utf-8"))
    return frozenset(entry["id"] for entry in data["capes"])


def profile_ids(data: dict) -> frozenset[str]:
    profile = data.get(PROFILE_KEY)
    if profile is None:
        return frozenset()
    if (not isinstance(profile, dict) or set(profile) != {"version", "group", "cape_ids"}
            or type(profile["version"]) is not int or profile["version"] != PROFILE_VERSION
            or profile["group"] != BASE_GROUP):
        raise ValueError("invalid TK access profile; restore or repair catalogue.json")
    ids = profile["cape_ids"]
    if (not isinstance(ids, list) or len(ids) > 2048
            or any(not isinstance(key, str) for key in ids)
            or len(set(ids)) != len(ids) or not set(ids) <= bundled_ids()):
        raise ValueError("invalid base-cape allowlist; custom IDs cannot enter the base collection")
    return frozenset(ids)


def base_ids(data: dict, state: dict) -> frozenset[str]:
    # Even reusing a removed built-in ID on approval must not share a private cape.
    approved = {sub["cape_id"] for sub in state["submissions"].values()
                if sub["status"] == "approved"}
    return profile_ids(data) - approved


def known_base_members(state: dict) -> set[str]:
    """Expose effective membership to staff without writing a grant on every join."""
    group = state["groups"][BASE_GROUP]
    return (state["players"].keys() | set(group["members"])) - set(group.get("excluded", ()))


def validate_assignments(data: dict, state: dict) -> None:
    ids = base_ids(data, state)
    if PROFILE_KEY in data and BASE_GROUP not in state["groups"]:
        raise ValueError("the base_capes group is missing; restore management.json")
    for entry in data["capes"]:
        if BASE_GROUP in entry.get("groups", []) and entry["id"] not in ids:
            raise ValueError("base_capes is reserved for bundled capes, not submitted/custom designs")


def _backup(path: Path) -> None:
    """Never overwrite migration backups; keep access lists private on POSIX."""
    if path.is_symlink():
        raise ValueError("access migration refuses a symlink: " + path.name)
    target = path.with_name(path.stem + ".pre-0.6.1-access" + path.suffix)
    if target.is_symlink():
        raise ValueError("access backup refuses a symlink: " + target.name)
    if target.exists():
        if not target.is_file():
            raise ValueError("access backup path is not a file: " + target.name)
        return
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(path.read_bytes())
            stream.flush()
            os.fsync(stream.fileno())
    except Exception:
        target.unlink(missing_ok=True)
        raise


def install_restricted_profile(manager) -> str:
    """Link bundled capes to the default group once. Keep later staff edits.

    The catalogue marker is written last. A failure leaves the profile unmarked
    and plugin startup fails without enabling appearance updates. Re-running is
    safe: the empty group created by an interrupted first write can be reused.
    Existing explicit grants/denies, player state and submissions are preserved.
    """
    with manager.lock:
        manager._check_external()
        if PROFILE_KEY in manager.data:
            validate_assignments(manager.data, manager.state)
            return "Base capes are available by default. Existing catalogue rules and blocks retained."
        data, state = deepcopy(manager.data), deepcopy(manager.state)
        existing = state["groups"].get(BASE_GROUP)
        if existing and (existing["members"] or existing["name"] != BASE_NAME):
            raise ValueError("base_capes is already in use; rename that existing group before this upgrade")
        if existing is None and len(state["groups"]) >= 64:
            raise ValueError("no group slot is available for base_capes; free a slot before upgrading")
        approved = {sub["cape_id"] for sub in state["submissions"].values()
                    if sub["status"] == "approved"}
        ids = sorted({entry["id"] for entry in data["capes"]} & bundled_ids() - approved)
        id_set = set(ids)
        state["groups"].setdefault(BASE_GROUP, {"name": BASE_NAME, "members": []})
        for entry in data["capes"]:
            entry.update(access="restricted", permission="",
                         groups=[BASE_GROUP] if entry["id"] in id_set else [])
        data[PROFILE_KEY] = {"version": PROFILE_VERSION, "group": BASE_GROUP, "cape_ids": ids}
        validate_assignments(data, state)
        capes = parse_catalogue(manager.root, data, {key: cape.pixels.rgba for key, cape in manager.capes.items()})
        _backup(manager.root / "catalogue.json")
        _backup(manager.state_path)
        manager._audit(state, "upgrade:0.6.1", "restricted_access_profile",
                       f"{len(data['capes'])} entries restricted; {len(ids)} bundled; explicit grants retained")
        manager._commit(state)
        manager._catalogue_commit(data, capes)
        return (f"Enabled {len(ids)} bundled capes by default. "
                "Prior rules backed up. Direct grants and explicit blocks preserved.")


def summary(manager, player: str | None = None) -> dict:
    with manager.lock:
        ids = base_ids(manager.data, manager.state)
        linked = [cape.id for cape in manager.capes.values()
                  if cape.id in ids and BASE_GROUP in cape.groups]
        group = manager.state["groups"][BASE_GROUP]
        result = {"group": BASE_GROUP, "linked_capes": len(linked),
                  "default_access": True, "members": len(known_base_members(manager.state)),
                  "custom_capes_included": 0}
        if player is not None:
            who = manager.resolve(player)
            result.update(player=who, member=who not in group.get("excluded", ()),
                          direct_grants=len(manager.state["grants"].get(who, [])),
                          explicit_blocks=len(manager.state["denies"].get(who, [])))
        return result
