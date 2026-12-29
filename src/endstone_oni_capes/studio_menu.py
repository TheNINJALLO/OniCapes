"""Device hints and navigation for the map-based wardrobe. No game calls."""
from __future__ import annotations

from dataclasses import dataclass

from .navigation import SECTIONS, View, collection_label, collections, matching, section_for
from .wardrobe import Catalogue


SHORT_TITLES = {'tk': 'The Kingdom', 'originals': 'Originals', 'custom': 'Custom designs'}


def platform(device_os):
    """Endstone 0.11.18 device_os labels. Unknown clients keep generic hints."""
    key = ''.join(ch for ch in str(device_os).casefold() if ch.isalnum())
    if key in ('windows', 'win32', 'uwp', 'macos', 'osx', 'linux', 'chromeos'):
        return 'PC'
    if key in ('android', 'google', 'ios', 'ipados', 'amazon', 'fireos', 'windowsphone'):
        return 'MOBILE'
    if key in ('playstation', 'sony', 'xbox', 'xboxone', 'switch', 'nintendo',
               'nintendoswitch', 'appletv', 'tvos'):
        return 'CONSOLE'
    return 'UNKNOWN'


def input_kind(device, mode):
    """Choose prompts from live input independently of the reported hardware."""
    if mode == 1:
        return 'KEYS'
    if mode == 2:
        return 'TOUCH'
    if mode in (3, 4, 5):
        return 'PAD'
    return {'PC': 'KEYS', 'MOBILE': 'TOUCH', 'CONSOLE': 'PAD'}.get(device, 'GENERIC')


@dataclass(frozen=True)
class Row:
    action: str
    title: str
    detail: str = ''
    entries: tuple = ()
    section: str = ''


@dataclass
class Page:
    title: str
    rows: tuple[Row, ...]
    focus: int = 0
    info: tuple = ()
    kind: str = ""

    def move(self, step):
        self.focus = (self.focus + step) % len(self.rows)

    def slot(self, slot):
        # Shoulder buttons and the mouse wheel wrap through nine hotbar slots.
        current = self.focus % 9
        if current == 0 and slot == 8:
            self.move(-1)
        elif slot == (current+1) % 9:
            self.move(1)
        elif 0 <= slot < 9 and self.focus-current+slot < len(self.rows):
            self.focus += slot-current


class Menu:
    """All paths operate on one immutable, permission-filtered snapshot."""
    def __init__(self, library: Catalogue):
        self.library = library
        self.progress = None
        self.locked = set()
        self.gallery = library.landing in ('gallery', 'filtered')
        self.message = ''
        self.filter_label = ''
        self.groups = []
        for key, title in SECTIONS:
            items = tuple(c for c in library.entries if section_for(c) == key)
            if items:
                self.groups.append(Row('group', SHORT_TITLES.get(key, title), str(len(items)), items, key))
        self.stack = [Page('WARDROBE', (
            Row('gallery', 'Browse capes', f'{len(library.entries)} designs', library.entries),
            Row('search', 'Search', 'Type a name on the sign'),
            Row('groups', 'Collections', 'Browse by theme'),
            Row('exit', 'Exit', 'Keep your current cape'),
        ))]
        if library.landing == 'groups':
            self.page.focus = 2
            self.choose()
        elif library.landing == 'search':
            self.page.focus = 1

    @property
    def page(self):
        return self.stack[-1]

    def back(self):
        """Return False at the top level, where Back closes the wardrobe."""
        self.message = ''
        if self.gallery:
            self.gallery = False
        elif len(self.stack) > 1:
            self.stack.pop()
        else:
            return False
        return True

    def choose(self):
        self.message = ''
        row = self.page.rows[self.page.focus]
        if self.progress and self.progress.choose(self, row):
            return None
        if row.action == 'groups':
            self.stack.append(Page('COLLECTIONS', tuple(self.groups)))
        elif row.action == 'group':
            buckets = collections(row.entries, row.section)
            if len(buckets) == 1:
                return Row('gallery', row.title, entries=row.entries)
            items = [Row('gallery', 'All designs', str(len(row.entries)), row.entries)]
            items.extend(Row('gallery', collection_label(key), str(len(entries)), tuple(entries))
                         for key, entries in buckets)
            self.stack.append(Page(row.title, tuple(items)))
        else:
            return row
        return None

    def search(self, query):
        return tuple(matching(self.library.entries, View(kind='capes', query=query)))

    def show(self, entries, label):
        self.gallery = True
        self.message = ''
        self.filter_label = label
        return Catalogue(entries, self.library.equipped)
