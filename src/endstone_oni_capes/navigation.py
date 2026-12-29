"""Pure category routing for the cape menus; no Endstone or filesystem writes.

The live catalogue remains the source of truth. Grouping is presentation only and
never grants access or changes IDs, categories, artwork, or saved choices.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from importlib.resources import files
import json
from typing import Iterable

from .catalogue import Cape

PAGE_SIZE = 10
SEARCH_LIMIT = 80
SECTIONS = (
    ("tk", "The Kingdom / TK"),
    ("communities", "Communities"),
    ("seasons", "Seasons"),
    ("holidays", "Holidays"),
    ("originals", "Original Collections"),
    ("custom", "Custom Creations"),
)
SECTION_LABELS = dict(SECTIONS)
MODES = ("available", "catalogue", "admin")


@dataclass(frozen=True)
class View:
    """An immutable screen and its return location. Not persisted player data."""
    kind: str = "home"
    mode: str = "available"
    section: str | None = None
    category: str | None = None
    query: str = ""
    page: int = 0
    parent: View | None = None


@lru_cache(maxsize=1)
def original_categories() -> frozenset[str]:
    """Read the original 40 collection names from the unchanged bundled artwork."""
    data = json.loads(files("endstone_oni_capes").joinpath("assets/catalogue.json").read_text())
    return frozenset(entry["category"].strip().casefold() for entry in data["capes"][:40])


def split_category(category: str) -> tuple[str, str]:
    head, separator, tail = category.strip().partition("|")
    return (head.strip().casefold(), tail.strip()) if separator and tail.strip() else ("", category.strip())


def section_for(cape: Cape) -> str:
    prefix, label = split_category(cape.category)
    normalized = label.casefold()
    if prefix in ("holiday", "holidays"):
        return "holidays"
    if prefix in ("season", "seasons"):
        return "seasons"
    if prefix in ("custom", "creation", "creations"):
        return "custom"
    if prefix in ("community", "communities"):
        return "tk" if normalized in ("the kingdom (tk)", "the kingdom / tk", "the kingdom", "tk") else "communities"
    if not prefix and normalized in ("the kingdom (tk)", "the kingdom / tk", "the kingdom", "tk"):
        return "tk"
    if not prefix and normalized in ("exiled", "dominion", "midgard"):
        return "communities"
    if not prefix and normalized in original_categories():
        return "originals"
    # Unknown categories must remain reachable, including empty legacy values.
    return "custom"


def clean_label(value: str, limit: int = 100) -> str:
    # Catalogue edits made outside the admin UI can contain formatting codes.
    # They must not insert fake rows, formatting, or bidi overrides into a menu.
    value = "".join(c for c in value if ord(c) >= 32 and c != "\x7f" and
                    c not in "\u2028\u2029\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")
    return value.replace("§", "")[:limit]


def collection_label(category: str) -> str:
    prefix, label = split_category(category)
    if prefix not in ("season", "seasons", "holiday", "holidays", "community", "communities", "custom", "creation", "creations"):
        label = category.strip()
    return clean_label(label, 60) or "Uncategorized"


def normalize_query(value: str) -> str:
    if not isinstance(value, str) or len(value) > SEARCH_LIMIT or any(ord(c) < 32 or c == "§" for c in value):
        raise ValueError(f"Use up to {SEARCH_LIMIT} characters without line breaks or formatting codes.")
    return value.strip()


def matching(capes: Iterable[Cape], view: View) -> list[Cape]:
    """Filter without reordering cape IDs; old All Capes pages remain stable."""
    query = view.query.casefold()
    return [cape for cape in capes
            if (view.section is None or section_for(cape) == view.section)
            and (view.category is None or cape.category == view.category)
            and (not query or query in " ".join((cape.id, cape.name, cape.category, cape.description,
                                               cape.author, SECTION_LABELS[section_for(cape)])).casefold())]


def collections(capes: Iterable[Cape], section: str) -> list[tuple[str, list[Cape]]]:
    buckets: dict[str, list[Cape]] = {}
    for cape in capes:
        if section_for(cape) == section:
            buckets.setdefault(cape.category, []).append(cape)
    preferred = {"spring": 0, "summer": 1, "autumn": 2, "fall": 2, "winter": 3} if section == "seasons" else {}
    if section == "communities":
        preferred = {"exiled": 0, "dominion": 1, "midgard": 2}
    return sorted(buckets.items(), key=lambda item: (
        preferred.get(collection_label(item[0]).casefold(), 100), collection_label(item[0]).casefold(), item[0]))


def paginate(rows: list, page: int) -> tuple[list, int, int]:
    pages = max(1, (len(rows) + PAGE_SIZE - 1) // PAGE_SIZE)
    page = max(0, min(page if type(page) is int else 0, pages - 1))
    return rows[page * PAGE_SIZE:(page + 1) * PAGE_SIZE], page, pages
