"""Private designs live outside the shared catalogue and optional texture pack."""
from __future__ import annotations

import base64
from hashlib import sha256
import re
import secrets
import time

from .catalogue import Cape
from .png import decode_png
from .protocol import CapePixels
from .progression import REDESIGN


def validate_slots(state, identity, text):
    records = state["designs"]
    if not isinstance(records, dict) or len(records) > 10000:
        raise ValueError("invalid creator slots")
    used = set()
    for who, entries in records.items():
        identity(who)
        if not isinstance(entries, dict):
            raise ValueError("invalid design record")
        for n, item in entries.items():
            if (n not in ("1", "2", "3", "4", "5", "6") or not isinstance(item, dict)
                    or not re.fullmatch(r"design_[0-9a-f]{24}", item.get("id", ""))
                    or item["id"] in used or type(item.get("approved_at")) is not int
                    or item["approved_at"] < 0 or not isinstance(item.get("png_base64"), str)
                    or len(item["png_base64"]) > 16384):
                raise ValueError("invalid private design")
            text(item.get("name"))
            used.add(item["id"])
    pending = set()
    for sub in state["submissions"].values():
        if "slot" in sub:
            key = sub["identity"], sub["slot"]
            if not key[0] or type(key[1]) is not int or not 1 <= key[1] <= 6:
                raise ValueError("invalid submission slot")
            if sub["status"] == "pending":
                if key in pending:
                    raise ValueError("multiple pending versions for a slot")
                pending.add(key)


def as_cape(item):
    rgba = decode_png(base64.b64decode(item["png_base64"], validate=True))
    pixels = CapePixels(item["id"], rgba, sha256(rgba).hexdigest())
    return Cape(item["id"], item["name"], "", "Custom | My designs", True, "", pixels,
                access="restricted", visible=False)


def load_designs(state, capes):
    owners, designs = {}, {}
    for who, entries in state["designs"].items():
        for item in entries.values():
            ident = item["id"]
            if ident in capes:
                raise ValueError("private design ID overlaps the public catalogue")
            owners[ident], designs[ident] = who, as_cape(item)
    return owners, designs


def slot_info(manager, who, *, artwork=False):
    count = manager.progress.count(who) if manager.progress else 1
    records = manager.state["designs"].get(who, {})
    result = []
    latest = {}
    for sid, sub in manager.state["submissions"].items():
        if sub["identity"] == who and "slot" in sub:
            latest[sub["slot"]] = (sid, sub)
    for slot in range(1, count+1):
        item = records.get(str(slot))
        wait = max(0, item["approved_at"] + REDESIGN - int(time.time())) if item else 0
        info = {"slot": slot, "wait_seconds": wait, "name": item["name"] if item else "",
                "status": "approved" if item else "empty", "id": item["id"] if item else ""}
        if item and artwork:
            info["png_base64"] = item["png_base64"]
        if slot in latest:
            sid, sub = latest[slot]
            if sub["status"] in ("pending", "rejected"):
                info.update(status=sub["status"], note=sub["note"], name=sub["name"])
                if artwork:
                    info["png_base64"] = base64.b64encode(manager._read_submission(sid)).decode()
        result.append(info)
    return result


def check_slot(manager, who, slot):
    if type(slot) is not int or not 1 <= slot <= manager.progress.count(who):
        raise ValueError("That design slot has not been earned.")
    info = slot_info(manager, who)[slot-1]
    if info["status"] == "pending":
        raise ValueError("This slot already has a design awaiting review.")
    if info["wait_seconds"]:
        raise ValueError("This slot can be redesigned 30 days after its last approval.")


def approve(manager, state, sid, sub, actor):
    who, slot = sub["identity"], sub["slot"]
    records = state["designs"].setdefault(who, {})
    previous = records.get(str(slot))
    if previous and previous["approved_at"] + REDESIGN > time.time():
        raise ValueError("This slot is still on cooldown.")
    ident = previous["id"] if previous else "design_" + secrets.token_hex(12)
    if ident in manager.capes or (not previous and ident in manager.designs):
        raise ValueError("Private ID collision. Retry approval.")
    item = {"id": ident, "name": sub["name"], "approved_at": int(time.time()),
            "png_base64": base64.b64encode(manager._read_submission(sid)).decode()}
    cape = as_cape(item)
    records[str(slot)] = item
    sub.update(status="approved", cape_id=ident, note="Approved by " + actor)
    manager._notice(state, sid, who, f"Your cape '{sub['name']}' is ready. Open My designs in the wardrobe.")
    manager._audit(state, actor, "approve_design", f"{sid} -> {ident}, slot {slot}")
    # One atomic management commit swaps only the approved version. A saved
    # selection continues to point at the stable ID through later redesigns.
    manager._commit(state)
    manager.owners[ident] = who
    manager.designs[ident] = cape
    return {"id": ident, "slot": slot, "submission": sid}
