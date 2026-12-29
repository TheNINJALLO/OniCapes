"""An immutable snapshot of reward goals for the built-in private map renderer."""
from __future__ import annotations

from .designs import slot_info
from .progression import PACKS, SLOTS
from .studio_menu import Row, Page
from .wardrobe import CapeEntry


class RewardsMenu:
    def __init__(self, menu, manager, who):
        self.progress, self.who = manager.progress, who
        with manager.lock:
            self.state = manager.progress.status(who)
            self.slots = slot_info(manager, who)
            self.enabled = manager.progress.config["enabled"]
            self.owned = {c.id: c for c in menu.library.entries}
            self.items = dict(self.owned)
            # Keep locked previews separate. They never enter search results,
            # the public selection API or the token's list of wearable digests.
            for c in manager.capes.values():
                if c.id not in self.items and manager.can_preview(who, c):
                    self.items[c.id] = CapeEntry(c.id, c.name, c.category, c.pixels.digest,
                                                c.pixels.width, c.pixels.height, c.pixels.rgba)
                    menu.locked.add(c.id)
            self.goals = {k: manager.progress.objectives(k) for k in PACKS}
        menu.progress = self
        home = menu.stack[0]
        rows = list(home.rows[:-1])
        if self.enabled:
            self.unread = [key for key in self.progress.unread(who)
                           if any(k in self.owned for k in PACKS[key].ids)]
            subtitle = "Challenges and rewards"
            if self.unread:
                subtitle = "1 new reward" if len(self.unread) == 1 else f"{len(self.unread)} new rewards"
            rows.append(Row("progress", "Progression", subtitle))
        count = "1 slot" if len(self.slots) == 1 else f"{len(self.slots)} slots"
        rows.append(Row("designs", "My designs", "Create a cape / " + count))
        home.rows = (*rows, home.rows[-1])
        if menu.library.landing == "designs":
            home.focus = len(rows)-1
            menu.choose()
        elif menu.library.landing == "progress" and self.enabled:
            home.focus = 3
            menu.choose()

    def _entries(self, pack):
        return tuple(self.items[k] for k in pack.ids if k in self.items)

    def _progress(self):
        result = []
        if self.unread:
            result.append(Row("rewards", "New rewards", str(len(self.unread))))
        for group, title in (("seasons", "Seasons"), ("communities", "Communities"),
                             ("holidays", "Holidays"), ("originals", "Originals"), ("kingdom", "The Kingdom")):
            keys = [key for p in PACKS.values() if p.group == group for key in p.ids if key in self.items]
            if keys:
                result.append(Row("tracks", title, f"{sum(k in self.owned for k in keys)}/{len(keys)}", section=group))
        result.append(Row("milestones", "Design slots", str(len(self.slots))))
        return Page("PROGRESSION", tuple(result))

    def _tracks(self, row):
        rows = []
        for key, p in PACKS.items():
            if p.group != row.section:
                continue
            items = self._entries(p)
            if not items:
                continue
            if all(c.id in self.owned for c in items):
                detail = "OWNED"
            elif p.hours:
                detail = f"{p.hours}H"
            elif key in self.state["active"]:
                scores = self.state["scores"].get(key, (0, 0, 0))
                detail = str(sum(v >= t[2] for v, t in zip(scores, self.goals[key]))) + "/3"
            else:
                detail = "LATER"
            rows.append(Row("track", p.title, detail, items, key))
        rows.sort(key=lambda row: row.detail == "LATER")
        return Page(row.title, tuple(rows))

    def _track(self, row):
        p = PACKS[row.section]
        count = sum(c.id in self.owned for c in row.entries)
        info = []
        if p.hours:
            info.append(("Active playtime", self.state["seconds"]//60, p.hours*60, "M"))
        elif p.group != "kingdom":
            scores = self.state["scores"].get(p.key, (0, 0, 0))
            info.extend((name, value, target, "") for value, (name, _, target)
                        in zip(scores, self.goals[p.key]))
        else:
            info.append(("First visit", 1, 1, ""))
        status = "COLLECTION COMPLETE" if count == len(row.entries) else (
            "EVENT CLOSED / PROGRESS KEPT" if row.detail == "LATER" else "REWARD TRACK")
        return Page(row.title, (Row("gallery", "Preview capes", entries=row.entries),),
                    info=(status, f"{count} / {len(row.entries)} unlocked", info), kind="goals")

    def _milestones(self):
        minutes = self.state["seconds"]//60
        info = [(f"{n} design slot" + ("s" if n > 1 else ""), minutes if h else 1,
                 h*60 if h else 1, "M" if h else "") for h, n in SLOTS]
        bonus = "Contest bonus earned" if self.state["bonus"] else "Build contest / +1 slot"
        return Page("DESIGN SLOTS", (Row("designs", "My designs"),),
                    info=(f"{minutes//60}H {minutes%60}M ACTIVE", bonus, info), kind="goals")

    def _designs(self):
        items = tuple(self.owned[x["id"]] for x in self.slots if x["id"] in self.owned)
        rows = [Row("gallery", "Wear designs", str(len(items)), items)] if items else []
        for item in self.slots:
            label = {"pending": "QUEUE", "rejected": "EDIT", "approved": "READY", "empty": "NEW"}[item["status"]]
            if item["wait_seconds"]:
                label = str((item["wait_seconds"]+86399)//86400) + "D"
            rows.append(Row("link", "Link slot " + str(item["slot"]), label, section=str(item["slot"])))
        rows.append(Row("milestones", "Earn slots", str(len(self.slots))))
        return Page("MY DESIGNS", tuple(rows))

    def choose(self, menu, row):
        if row.action == "progress":
            page = self._progress()
        elif row.action == "rewards":
            page = Page("NEW REWARDS", tuple(Row("reward", PACKS[k].title, "NEW",
                tuple(self.owned[ident] for ident in PACKS[k].ids if ident in self.owned), k)
                for k in self.unread))
        elif row.action == "reward":
            self.progress.mark_seen(self.who, row.section)
            page = Page(row.title, (Row("gallery", "Choose a cape", entries=row.entries),),
                        info=row.entries, kind="reward")
        elif row.action == "tracks":
            page = self._tracks(row)
        elif row.action == "track":
            page = self._track(row)
        elif row.action == "designs":
            page = self._designs()
        elif row.action == "milestones":
            page = self._milestones()
        elif row.action == "return":
            menu.back()
            return True
        else:
            return False
        # Keep alternating "Earn slots" / "My designs" bounded.
        if len(menu.stack) >= 2 and menu.stack[-2].title == page.title:
            menu.stack.pop()
        else:
            menu.stack.append(page)
        return True


def show_link(plugin, player, menu, slot):
    try:
        if not plugin._backend or not plugin._backend.config["player_submissions"]:
            raise ValueError("Creator service unavailable")
        existing = plugin._backend.config["public_origin"]
        address = existing.removeprefix("https://") + "/creator" if existing else "Ask staff for the creator address"
        if existing and len(address) > 117:
            plugin._tell(player, existing + "/creator")
            address = "See the creator link in chat"
        code = plugin.manager.ticket(plugin._identity(player), slot)
        info = (code, address, f"Slot {slot} / One use / 1 hour")
    except (OSError, ValueError) as exc:
        info = ("OFFLINE", str(exc), "Ask staff for help")
    menu.stack.append(Page("LINK A PHONE", (Row("return", "Back"),), info=info, kind="code"))
