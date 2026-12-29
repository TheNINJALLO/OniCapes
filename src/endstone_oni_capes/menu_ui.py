"""Category-first native Endstone forms, with live access checks on every click.

All calls run on the server thread. Browsing only reads catalogue data; no skin
packets, world-pack rebuilds, or preference writes are caused by opening a menu.
"""
from __future__ import annotations

from dataclasses import replace
import json
from typing import Callable

from endstone.form import ActionForm, Button, ModalForm, TextInput

from .navigation import (MODES, SECTIONS, SECTION_LABELS, SEARCH_LIMIT, View,
                         clean_label, collection_label, collections, matching,
                         normalize_query, paginate, section_for)


def _permission(mode: str) -> str:
    return "oni_capes.admin" if mode == "admin" else "oni_capes.use"


def _valid(p, player, mode: str, owner: str | None = None) -> bool:
    return (mode in MODES and p._running and p._ready and
            (owner is None or p._who(player) == owner) and player.has_permission(_permission(mode)))


def _snapshot(p, player, mode: str):
    # Adopt backend approvals/revocations before reading the live cape objects.
    p._sync_management()
    capes = list(p.capes.values())
    allowed = {cape.id for cape in capes if p._allowed(player, cape)}
    if mode == "available":
        capes = [cape for cape in capes if cape.id in allowed]
    elif mode == "catalogue":
        capes = [cape for cape in capes if cape.enabled and (cape.visible or cape.id in allowed)]
    return capes, allowed


def _count(capes, allowed, mode):
    n = len(capes)
    if mode == "admin":
        return f"{n} entries"
    if mode == "catalogue":
        return f"{n} listed | {sum(c.id in allowed for c in capes)} available"
    return f"{n} available"


def _title(view: View) -> str:
    if view.kind == "home":
        return "Cape categories"
    if view.query:
        return "Search: " + clean_label(view.query, 44)
    if view.category is not None:
        return collection_label(view.category)
    if view.section:
        return SECTION_LABELS[view.section]
    return "All capes"


def _send(p, player, title, content, choices, mode):
    if not _valid(p, player, mode):
        return
    owner = p._who(player)

    def submit(current, index):
        if not _valid(p, current, mode, owner) or type(index) is not int or not 0 <= index < len(choices):
            return
        # A cape may be approved, hidden, disabled or revoked after a form opens.
        p._sync_management()
        choices[index][1](current)

    p._show_form(player, ActionForm(title=title, content=content,
                               buttons=[Button(text=label, icon=icon) for label, action, icon in choices],
                               on_submit=submit))


def home(p, player, mode="available"):
    show(p, player, View(mode=mode))


def all_capes(p, player, page=0, category=None, query="", mode="available"):
    """Compatibility entry point for explicit flat/category/search commands."""
    try:
        query = normalize_query(query)
    except ValueError as exc:
        p._tell(player, str(exc))
        return
    show(p, player, View(kind="capes", mode=mode, category=category, query=query,
                         page=page, parent=View(mode=mode)))


def show(p, player, view: View):
    if not _valid(p, player, view.mode):
        return
    capes, allowed = _snapshot(p, player, view.mode)
    choices = []

    def add(label, callback, icon=None):
        choices.append((label, callback, icon))

    def icon_for(rows):
        return p._cape_icon(rows[0].id) if rows else None

    if view.kind == "home":
        for key, name in SECTIONS:
            rows = [c for c in capes if section_for(c) == key]
            child = View(kind="capes" if key == "tk" else "collections", mode=view.mode,
                         section=key, parent=view)
            add(name + "\n" + _count(rows, allowed, view.mode), lambda u, v=child: show(p, u, v), icon_for(rows))
        add("All capes\n" + _count(capes, allowed, view.mode),
            lambda u: show(p, u, View(kind="capes", mode=view.mode, parent=view)))
        add("Search capes", lambda u: search(p, u, view))
        if view.mode == "admin":
            add("Administration home", lambda u: _admin_home(p, u))
        else:
            add("Cape options & creator", lambda u: options(p, u, view))
            mode = "catalogue" if view.mode == "available" else "available"
            add("Browse full catalogue / locked capes" if mode == "catalogue" else "Show only my available capes",
                lambda u: home(p, u, mode))
        content = ("Choose a collection.\n" + _count(capes, allowed, view.mode) +
                   ("\nStaff view includes disabled and hidden capes." if view.mode == "admin" else
                    "\nCurrent: " + clean_label(p._current_label(player), 80)))
        title = "TK | Cape categories" if view.mode == "available" else "TK | " + ("Manage categories" if view.mode == "admin" else "Catalogue categories")
    elif view.kind == "collections":
        rows = collections(capes, view.section)
        visible, page, pages = paginate(rows, view.page)
        view = replace(view, page=page)
        for category, items in visible:
            child = View(kind="capes", mode=view.mode, section=view.section, category=category, parent=view)
            add(collection_label(category) + "\n" + _count(items, allowed, view.mode),
                lambda u, v=child: show(p, u, v), icon_for(items))
        if page:
            add("Previous page", lambda u: show(p, u, replace(view, page=page - 1)))
        if page + 1 < pages:
            add("Next page", lambda u: show(p, u, replace(view, page=page + 1)))
        section_rows = matching(capes, view)
        if rows:
            add("All " + SECTION_LABELS[view.section] + " capes", lambda u: show(p, u, View(
                kind="capes", mode=view.mode, section=view.section, parent=view)))
            add("Search this section", lambda u: search(p, u, view))
        _back(p, add, view)
        title = "TK | " + SECTION_LABELS[view.section]
        content = ("Cape categories > " + SECTION_LABELS[view.section] +
                   f"\nPage {page + 1} of {pages} | {len(rows)} collections\n" + _count(section_rows, allowed, view.mode))
        if not rows:
            content += "\nNo capes are listed here for you yet."
            if view.section == "custom":
                content += " Approved designs appear here when their category is a custom collection."
    else:
        matches = matching(capes, view)
        visible, page, pages = paginate(matches, view.page)
        view = replace(view, page=page)
        selected = p.preferences.get(p._identity(player))
        for cape in visible:
            if view.mode == "admin":
                mark = "[DISABLED] " if not cape.enabled else "[HIDDEN] " if not cape.visible else ""
                callback = lambda u, key=cape.id: _admin_cape(p, u, key, view)
            elif view.mode == "catalogue":
                mark = "[AVAILABLE] " if cape.id in allowed else "[LOCKED] "
                callback = lambda u, key=cape.id: detail(p, u, key, view)
            else:
                mark = "[SELECTED] " if cape.id == selected else ""
                callback = lambda u, key=cape.id: detail(p, u, key, view)
            add(mark + clean_label(cape.name, 80) + "\n" + clean_label(cape.category, 60), callback, p._cape_icon(cape.id))
        if page:
            add("Previous page", lambda u: show(p, u, replace(view, page=page - 1)))
        if page + 1 < pages:
            add("Next page", lambda u: show(p, u, replace(view, page=page + 1)))
        _back(p, add, view)
        add("Search this collection" if view.section or view.category is not None else "Search capes",
            lambda u: search(p, u, view))
        title = "TK | " + _title(view)
        crumbs = ["Cape categories"]
        if view.section:
            crumbs.append(SECTION_LABELS[view.section])
        if view.category is not None:
            crumbs.append(collection_label(view.category))
        content = " > ".join(crumbs) + f"\nPage {page + 1} of {pages} | " + _count(matches, allowed, view.mode)
        if view.query:
            content += "\nSearch: " + clean_label(view.query, SEARCH_LIMIT)
        if not matches:
            content += "\nNo matching capes. Use Back or change the search."
        if view.mode == "available":
            content += "\nCurrent: " + clean_label(p._current_label(player), 80) + "\nSelect a cape for details, then choose Equip."
        elif view.mode == "catalogue":
            content += "\nLocked capes need staff-assigned access."
    if view.mode != "admin" and (p.engine.paused or p.engine.fault or not p._protocol_ok):
        content += "\nAppearance writes are currently disabled."
    add("Close menu", lambda u: None)
    _send(p, player, title, content, choices, view.mode)


def _back(p, add, view):
    parent = view.parent or View(mode=view.mode)
    add("Back to " + _title(parent), lambda u: show(p, u, parent))
    if parent.kind != "home":
        add("Cape menu home", lambda u: home(p, u, view.mode))


def equip(p, player, key, view):
    if not _valid(p, player, view.mode) or view.mode == "admin":
        return
    p._sync_management()
    if p._select(player, key):
        # Close on success so the player can inspect the committed cape in-world.
        # Reopening /capes goes to categories, not an internal renderer form.
        return
    from .cape_status import selection_blocker
    problem = selection_blocker(p, player, key)
    _send(p, player, "TK | Cape not changed",
          str(problem) if problem else "The selection could not be saved or is cooling down. Your previous selection remains. Check the chat message for details.",
          [("Back to cape details", lambda u: detail(p, u, key, view), None),
           ("Back to collection", lambda u: show(p, u, view), None),
           ("Close menu", lambda u: None, None)], view.mode)


def detail(p, player, key, view):
    if not _valid(p, player, view.mode):
        return
    capes, allowed = _snapshot(p, player, view.mode)
    cape = next((c for c in capes if c.id == key), None)
    if cape is None:
        p._tell(player, "That cape is no longer listed for you.")
        show(p, player, view)
        return
    selected = p.preferences.get(p._identity(player)) == key
    lines = [clean_label(cape.name, 80), "Collection: " + clean_label(cape.category, 100),
             clean_label(cape.description, 400),
             "Credit: " + clean_label(cape.author or "TK collection", 80),
             "Access: " + ("Available to you" if key in allowed else "Locked. Staff must grant access."),
             "Selection: " + ("Currently selected" if selected else "Not selected")]
    if p.engine.fault or p.engine.paused or not p._protocol_ok:
        lines.append("Appearance updates are stopped. Equipping cannot bypass the server safety checks.")
    images = p._cape_images(key)
    lines.append("The button image shows this cape. These are artwork previews, not a 3D player model.")
    if not images.get("ready"):
        lines.append(images.get("message", "Cape image not loaded."))
    choices = []
    if key in allowed:
        choices.append(("Equip this cape" if not selected else "Reapply selected cape", lambda u: equip(p, u, key, view), p._cape_icon(key)))
    if images.get("ready"):
        choices.append(("Inspect outer and inner cape faces", lambda u: artwork_detail(p, u, key, view), images["both"][:-4]))
    choices.extend([("Cape website / artwork", lambda u: website(p, u, view, key), None),
                    ("Back to collection", lambda u: show(p, u, view), None),
                    ("Cape menu home", lambda u: home(p, u, view.mode), None),
                    ("Close menu", lambda u: None, None)])
    _send(p, player, "TK | " + clean_label(cape.name, 70), "\n\n".join(lines), choices, view.mode)


def website(p, player, origin=None, key=None):
    from .backend import load_backend_config
    origin = origin or View()
    try:
        address = load_backend_config(p.root).get("public_origin", "")
    except (ValueError, OSError):
        address = ""
    content = ("Cape catalogue and Creator Studio\n" + (address or "Ask staff for the cape website address.") +
               "\nOpen the site on your phone or computer. No server resource pack is needed.")
    if key:
        # Recheck discoverability before repeating details of private artwork.
        capes, _ = _snapshot(p, player, origin.mode)
        cape = next((c for c in capes if c.id == key), None)
        if cape:
            content += "\nSearch for: " + clean_label(cape.name, 80)
    content += "\nPublic galleries only list publicly discoverable designs. Staff can review hidden private artwork in the admin area."
    _send(p, player, "TK | Cape website", content,
          [("Back", lambda u: detail(p, u, key, origin) if key else options(p, u, origin), None),
           ("Close menu", lambda u: None, None)], origin.mode)


def inbox(p, player, origin):
    rows = p.manager.notices(p._identity(player), include_delivered=True)[-20:]
    content = "\n\n".join(note["message"] for nid, note in rows) or "No cape review messages yet."
    p._notice_ack_queue.setdefault(p._identity(player), set()).update(nid for nid, _ in rows)
    _send(p, player, "TK | My approval messages", content,
          [("Back to options", lambda u: options(p, u, origin), None),
           ("Close menu", lambda u: None, None)], origin.mode)


def search(p, player, origin: View):
    if not _valid(p, player, origin.mode):
        return
    owner = p._who(player)

    def submit(current, values):
        if not _valid(p, current, origin.mode, owner):
            return
        try:
            # Older Endstone bindings returned serialized JSON; newer ones expose
            # the decoded JsonArray. Accept both shapes, never arbitrary objects.
            if isinstance(values, str):
                if len(values) > 1024:
                    raise ValueError("Search response is too large.")
                values = json.loads(values)
            if not isinstance(values, (list, tuple)) or len(values) != 1:
                raise ValueError("Invalid search response.")
            query = normalize_query(values[0])
        except (TypeError, ValueError) as exc:
            p._tell(current, str(exc))
            return
        show(p, current, View(kind="capes", mode=origin.mode, section=origin.section,
                              category=origin.category, query=query,
                              parent=(origin.parent if origin.query else origin) or View(mode=origin.mode)))

    def close(current):
        if _valid(p, current, origin.mode, owner):
            show(p, current, origin)

    p._show_form(player, ModalForm(title="TK | Search capes", controls=[TextInput(
        label=f"Search name, theme, ID or creator (up to {SEARCH_LIMIT} characters)",
        placeholder="Example: Christmas, Midgard, crown", default_value=origin.query)],
        submit_button="Search", on_submit=submit))


def options(p, player, origin=None):
    origin = origin or View()
    choices = [
        ("Restore my original cape", lambda u: p._select(u, None), None),
        ("Hide my cape", lambda u: p._select(u, "none"), None),
        ("Wear a random available cape", p._random, None),
        ("Create and submit a cape", p._submission_code, None),
        ("My approval messages", lambda u: inbox(p, u, origin), None),
        ("Cape website / artwork", lambda u: website(p, u, origin), None),
        ("Skin compatibility settings", lambda u: p._compatibility_menu(u), None),
        ("Connection / appearance status", p._player_status, None),
        ("Back to cape categories", lambda u: show(p, u, origin), None),
        ("Close menu", lambda u: None, None),
    ]
    _send(p, player, "TK | Cape options & creator", "Current: " + clean_label(p._current_label(player), 80) +
          "\nWear actions close this menu. Create a design or read staff decisions without changing your cape.", choices, origin.mode)


def _admin_home(p, player):
    from . import admin_ui
    admin_ui.home(p, player)


def _admin_cape(p, player, key, view):
    from . import admin_ui
    admin_ui.cape(p, player, key, on_back=lambda u: show(p, u, view))


def artwork_detail(p, player, key, view):
    if not _valid(p, player, view.mode): return
    capes, allowed = _snapshot(p, player, view.mode)
    cape = next((c for c in capes if c.id == key), None)
    if cape is None:
        p._tell(player, "This cape is no longer listed for you.")
        return
    images = p._cape_images(key)
    choices = []
    if images.get("ready"):
        for face, label in (("outer", "Outer face"), ("inner", "Inner face")):
            choices.append((label + " / return to details", lambda u: detail(p, u, key, view), images[face][:-4]))
    if key in allowed:
        choices.append(("Equip this cape", lambda u: equip(p, u, key, view), p._cape_icon(key)))
    choices.extend([("Back to details", lambda u: detail(p, u, key, view), None), ("Close menu", lambda u: None, None)])
    _send(p, player, "TK | Cape artwork", clean_label(cape.name, 80) + "\n" + images.get("message", "") +
          "\nNative buttons show small images. /tkwardrobe shows a larger two-face preview when the companion is installed.", choices, view.mode)
