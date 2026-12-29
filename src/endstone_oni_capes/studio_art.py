"""Oni's 4 by 3 wall of private maps. All drawing is in opaque RGBA pixels."""
from __future__ import annotations

from functools import lru_cache
from math import isqrt
from unicodedata import normalize

from .cape_faces import face_rgba

WIDTH, HEIGHT, PAGE = 512, 384, 9
INK, SLATE, RULE = '101723', '1d2b3e', '37485c'
TEXT, MUTED, GOLD, MINT = 'fffae4', 'adc1d5', 'ffcb71', '6df1cb'

# Five columns per glyph, with the low bit at the top. A fixed pixel grid
# keeps text sharp across map boundaries, even without a font on the server.
_FONT = dict(zip(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 /-+.:'?<>|()",
    (bytes.fromhex(s) for s in """
    7e0909097e 7f49494936 3e41414122 7f4141221c 7f49494941 7f09090901
    3e4141497a 7f0808087f 00417f4100 2040413f01 7f08142241 7f40404040
    7f020c027f 7f0204087f 3e4141413e 7f09090906 3e4151215e 7f09192946
    2649494932 01017f0101 3f4040403f 1f2040201f 7f2018207f 6314081463
    0304780403 6151494543 3e5149453e 00427f4000 6251494946 2241494936
    1814127f10 2745454539 3e49494932 0161190503 3649494936 264949493e
    0000000000 6010080403 0808080808 08083e0808 0060600000 0036360000
    0000030000 0201590906 0814224100 0041221408 00007f0000 001c224100 0041221c00
    """.split()), strict=True))


@lru_cache(maxsize=128)
def _color(rgb):
    return bytes.fromhex(rgb + 'ff')


class Panel:
    def __init__(self, base=None):
        self.buf = bytearray(base or _color(INK) * (WIDTH * HEIGHT))

    def rect(self, x, y, w, h, rgb):
        assert 0 <= x <= x+w <= WIDTH and 0 <= y <= y+h <= HEIGHT
        line = _color(rgb) * w
        i = (y*WIDTH + x)*4
        for _ in range(h):
            self.buf[i:i+len(line)] = line
            i += WIDTH*4

    def box(self, x, y, w, h, rgb, cut=3):
        self.rect(x+cut, y, w-2*cut, h, rgb)
        self.rect(x, y+cut, w, h-2*cut, rgb)

    def oval(self, x, y, a, b, rgb):
        for dy in range(-b, b+1):
            dx = isqrt(a*a*(b*b-dy*dy)) // b
            self.rect(x-dx, y+dy, 2*dx+1, 1, rgb)

    def label(self, x, y, value, color=TEXT, scale=1, center=False, limit=48):
        value = ''.join(ch for ch in normalize('NFKD', value.upper())
                        if not 0x300 <= ord(ch) <= 0x36f)
        if len(value) > limit:
            value = value[:limit-2] + '..'
        if center:
            x -= (len(value)*6-1)*scale//2
        for letter in value:
            for col, bits in enumerate(_FONT.get(letter, _FONT['?'])):
                for row in range(7):
                    if bits & (1 << row):
                        self.rect(x+col*scale, y+row*scale, scale, scale, color)
            x += 6*scale

    def cape(self, x, y, rgba):
        # Nearest-neighbour sampling of the actual wearable face, including
        # the player's approved custom designs. No resource-pack paths.
        face = face_rgba(rgba, 'outer')
        for j in range(16):
            for i in range(10):
                start = (j*10+i)*4
                r, g, b, a = face[start:start+4]
                if a:
                    rgb = bytes((v*a + 24*(255-a))//255 for v in (r, g, b))
                    line = (rgb + b'\xff')*4
                    off = ((y+j*4)*WIDTH + x+i*4)*4
                    for _ in range(4):
                        self.buf[off:off+16] = line
                        off += WIDTH*4


@lru_cache(maxsize=1)
def _backdrop():
    a = Panel()
    a.rect(0, 0, WIDTH, 3, GOLD)
    a.rect(0, 4, WIDTH, 46, '162234')
    # Two horns and a split mask, drawn symmetrically.
    for dy, line in enumerate((
        '#           #', '##         ##', ' ##   #   ## ', ' ### ### ### ',
        '  #########  ', ' ###     ### ', ' ## ## ## ## ', '  ##  #  ##  ',
        '  ###   ###  ', '   # ### #   ', '    #   #    ',
    )):
        for dx, bit in enumerate(line):
            if bit == '#':
                a.rect(14+dx*3, 10+dy*3, 3, 3, 'ff785c')
    a.label(63, 13, "ONI", GOLD, 3)
    a.label(129, 13, "CAPES", TEXT, 3)
    a.rect(62, 39, 154, 1, RULE)
    a.rect(0, 50, WIDTH, 1, RULE)
    a.rect(0, 343, WIDTH, 1, RULE)
    a.box(276, 61, 224, 272, RULE)
    a.box(277, 62, 222, 270, SLATE)
    # Twilight, moon, clouds and a layered mountain skyline.
    for y, c in enumerate(('24304c','29395b','35496b','405477','525e81',
                           '69668b','8b7189','b67983','db8c75','ffb36e')):
        a.rect(280, 65+y*20, 216, 20, c)
    for r, c in ((94, 'a57185'), (87, 'db7a75'), (81, 'ffb878')):
        a.oval(388, 167, r, r, c)
    for x, y in ((298,88),(456,78),(316,118),(478,107),(287,160),(473,137),(329,81)):
        a.rect(x-2, y, 5, 1, TEXT)
        a.rect(x, y-2, 1, 5, TEXT)
    for x, y in ((280, 148), (433, 127), (459, 185), (293, 174)):
        a.rect(x, y, 36, 2, 'ffce98')
        a.rect(x+6, y-4, 19, 4, 'ffce98')
        a.rect(x+12, y+4, 23, 1, 'ffce98')
    for tops, color in (((199,179,220,182,224,190,218,182,206), '634e70'),
                        ((203,223,210,243,225,228,204,227,196), '41395c'),
                        ((227,240,263,245,265,255,233,250,223), '272c4b')):
        for i in range(108):
            k, d = divmod(i*8, 108)
            y = tops[k] + (tops[k+1]-tops[k])*d//108
            a.rect(280+i*2, y, 2, 275-y, color)
    a.rect(280, 275, 216, 54, '192438')
    for y, color in ((308, INK), (303, GOLD), (301, '384965')):
        a.oval(388, y, 81, 14, color)
    a.oval(388, 301, 60, 9, '172137')
    a.oval(388, 301, 40, 6, INK)
    return bytes(a.buf)


def _controls(a, kind, gallery, home, locked=False):
    action, back = ('GOALS' if locked else 'EQUIP' if gallery else 'OPEN'), ('EXIT' if home else 'BACK')
    if kind == 'TOUCH':
        a.label(256, 346, 'TAP HOTBAR SLOTS', MUTED, center=True)
        controls = [('1', 'PREV'), ('2', 'NEXT'), ('3', action), ('4', back)]
        if gallery:
            controls.append(('6', 'TURN'))
    else:
        keys = {'KEYS': ('WHEEL', 'SPACE', 'SHIFT'), 'PAD': ('L/R', 'JUMP', 'SNEAK')}
        move, choose, leave = keys.get(kind, ('SLOT', 'JUMP', 'SNEAK'))
        controls = [(move, 'PICK' if gallery else 'MOVE')]
        if gallery:
            controls.append(('HIT', 'TURN'))
        controls.extend(((choose, action), (leave, back)))
    width = sum(12*(len(k)+len(v))+13 for k, v in controls)
    gap = (WIDTH-width)//len(controls)
    x, y = gap//2, 356 if kind == 'TOUCH' else 352
    for key, label in controls:
        length = len(key)*12+9
        primary = label == action
        a.box(x, y, length, 24, MINT if primary else SLATE)
        a.label(x+5, y+5, key, INK if primary else GOLD, 2)
        a.label(x+length+6, y+5, label, TEXT, 2)
        x += length+4+12*len(label)+gap


def _icon(a, x, y, action, color):
    if action == 'search':
        a.oval(x+12, y+12, 11, 11, color)
        a.oval(x+12, y+12, 7, 7, INK)
        for i in range(5):
            a.rect(x+19+i*2, y+19+i*2, 5, 5, color)
    elif action == 'gallery':
        for i in (2, 18):
            for j in (2, 18):
                a.box(x+i, y+j, 12, 12, color, 2)
    elif action == 'groups':
        for d in (0, 7, 14):
            a.box(x+2+d, y+2+d, 16, 17, color, 2)
            a.box(x+5+d, y+5+d, 10, 11, INK, 1)
    else:
        a.rect(x+1, y+3, 15, 26, color)
        a.rect(x+5, y+7, 12, 18, INK)
        a.rect(x+10, y+14, 19, 4, color)
        for i in range(5):
            a.rect(x+19+i*2, y+6+i*2, 4, 4, color)
            a.rect(x+19+i*2, y+22-i*2, 4, 4, color)


def _details(a, page):
    scale = 2 if len(page.title) <= 20 else 1
    a.label(16, 65, page.title, TEXT, scale, limit=39)
    if page.kind == "reward":
        a.label(137, 94, "COLLECTION UNLOCKED", GOLD, 2, center=True)
        a.label(137, 119, f"{len(page.info)} CAPES / YOURS TO KEEP", MINT, center=True)
        for i, cape in enumerate(page.info[:10]):
            x, y = 16+(i % 5)*49, 140+(i//5)*74
            a.box(x-2, y-2, 44, 68, SLATE)
            a.cape(x, y, cape.rgba)
    elif page.kind == "goals":
        status, detail, goals = page.info
        a.label(16, 91, status, GOLD, limit=38)
        a.label(16, 106, detail, MUTED, limit=38)
        for i, (name, done, target, suffix) in enumerate(goals):
            y = 126+i*40
            a.box(12, y, 251, 37, SLATE)
            scale = 2 if len(name) <= 19 else 1
            a.label(20, y+3, name, TEXT, scale, limit=30)
            value = "COMPLETE"
            if done < target:
                value = (f"{done//60}H {done%60}M / {target//60} HOURS" if suffix == "M"
                         else f"{done} / {target}")
            a.label(20, y+20, value, MINT if done >= target else GOLD, limit=35)
            a.rect(20, y+30, 235, 4, RULE)
            if done:
                a.rect(20, y+30, min(235, 235*done//target), 4, MINT)
    else:
        code, address, detail = page.info
        a.label(16, 98, "OPEN THE CREATOR ON YOUR PHONE", GOLD)
        for n in range(0, min(len(address), 117), 39):
            a.label(16, 116+n//39*13, address[n:n+39], TEXT)
        a.box(12, 164, 250, 61, SLATE)
        a.label(137, 182, code, GOLD, 3, center=True)
        a.label(137, 236, detail, TEXT, center=True, limit=38)
        a.label(137, 255, "PRIVATE / NEVER SHARE YOUR CODE", MINT, center=True)
        a.label(137, 272, "A NEW CODE REPLACES THE LAST ONE", MUTED, center=True)
    a.box(12, 294, 251, 36, MINT)
    a.label(137, 305, page.rows[0].title, INK, 2, center=True)


def _menu(a, menu, kind, editing):
    page = menu.page
    if editing:
        a.label(15, 64, 'SEARCH CAPES', GOLD, 2)
        a.label(15, 88, 'Type a name or theme', TEXT, 2)
        a.label(15, 112, 'Try winter or kingdom', MINT)
        a.label(15, 294, 'Leave blank to cancel', MUTED)
        a.label(15, 312, 'Only available capes are shown', MUTED)
        prompt = 'ESC TO SEARCH' if kind == 'KEYS' else 'CLOSE SIGN TO SEARCH'
        a.label(256, 359, prompt, TEXT, 2, center=True)
        return
    if page.kind:
        _details(a, page)
        _controls(a, kind, False, False)
        return
    start = page.focus//9*9
    rows = page.rows[start:start+9]
    home = len(menu.stack) == 1
    a.label(13, 62, page.title, TEXT, 2, limit=15)
    if len(page.rows) > 9:
        a.label(234, 66, f'{start//9+1}/{(len(page.rows)+8)//9}', GOLD, center=True, limit=8)
    else:
        a.label(229, 65, f'{page.focus+1} / {len(page.rows)}', MUTED, center=True)
    h = min(62, 248//len(rows))
    for i, row in enumerate(rows):
        y, active = 86+i*h, i+start == page.focus
        color = MINT if active else RULE
        a.box(12, y, 253, h-4, color)
        a.box(14, y+2, 249, h-8, '20424c' if active else SLATE)
        mid = y+(h-4)//2
        if active:
            a.rect(12, mid-8, 4, 16, MINT)
        if home and len(page.rows) > 4:
            a.label(23, mid-7, str(i+1) if kind == 'KEYS' else '>', MINT if active else MUTED, 2)
            a.label(46, mid-13, row.title, TEXT, 2, limit=16)
            detail = menu.message if row.action == 'search' and menu.message else row.detail
            a.label(46, mid+6, detail, GOLD if active else MUTED, limit=32)
        elif home:
            a.box(21, mid-21, 42, 42, INK)
            _icon(a, 26, mid-16, row.action, MINT if active else GOLD)
            a.label(74, mid-14, row.title, TEXT, 2)
            detail = menu.message if row.action == 'search' and menu.message else row.detail
            a.label(74, mid+9, detail, GOLD if detail != row.detail else MUTED, limit=28)
        else:
            scale = 2 if len(row.title.upper()) <= (14 if len(row.detail) < 6 else 13) else 1
            a.label(24, mid-4, str(i+1) if kind != 'TOUCH' else '>', MINT if active else MUTED)
            a.label(39, mid-7*scale//2, row.title, TEXT, scale, limit=14 if scale == 2 else 26)
            a.label(225, mid-4, row.detail, GOLD, center=True, limit=7)
        if active:
            a.label(246, mid-7, '>', MINT, 2)
        elif home and kind == 'KEYS':
            a.label(249, mid-4, str(i+1), MUTED)
    _controls(a, kind, False, home)


def render(catalogue, index, *, menu=None, device='PC', kind='KEYS', editing=False):
    """Return a single 512x384 canvas so page changes cannot mix viewers."""
    entries = catalogue.entries
    page = index // PAGE
    a = Panel(_backdrop())
    gallery = menu is None or menu.gallery
    title = f'{page+1:02}/{(len(entries)+8)//9:02}' if gallery else device
    a.label(268, 12, title, GOLD, 2, center=True, limit=7)
    hint = f'{device} / {kind}' if gallery else {'KEYS': 'KEYBOARD', 'PAD': 'CONTROLLER'}.get(kind, kind)
    a.label(268, 33, hint, MUTED, center=True, limit=16)
    selected = entries[index]
    large = len(selected.name.upper()) <= 15
    a.label(414, 12 if large else 16, selected.name, TEXT, 2 if large else 1,
            center=True, limit=15 if large else 28)
    subtitle = 'EQUIPPED' if selected.id == catalogue.equipped else selected.category
    locked = bool(gallery and menu and selected.id in menu.locked)
    if locked:
        subtitle = "LOCKED / VIEW GOALS"
    elif gallery and menu and menu.filter_label:
        subtitle = menu.filter_label
    a.label(414, 33, subtitle, MINT, center=True, limit=27)
    if not gallery:
        _menu(a, menu, kind, editing)
        return bytes(a.buf)
    _controls(a, kind, True, False, locked)
    for slot in range(PAGE):
        x, y = 12+(slot % 3)*87, 61+(slot//3)*93
        i = page*PAGE + slot
        if i >= len(entries):
            a.box(x, y, 80, 86, '151f2e')
            a.label(x+38, y+39, '-', RULE)
            continue
        entry = entries[i]
        focus = i == index
        a.box(x, y, 80, 86, MINT if focus else RULE, 4)
        a.box(x+2, y+2, 76, 82, '214c53' if focus else SLATE, 3)
        a.box(x+20, y+12, 43, 67, '0d1421', 2)
        a.cape(x+20, y+10, entry.rgba)
        if kind != 'TOUCH':
            a.label(x+7, y+8, str(slot+1), MINT if focus else MUTED)
        if menu and entry.id in menu.locked:
            a.box(x+62, y+12, 13, 10, GOLD, 1)
            a.box(x+64, y+6, 9, 9, GOLD, 2)
            a.rect(x+66, y+8, 5, 4, INK)
            a.rect(x+68, y+15, 2, 4, INK)
        if entry.id == catalogue.equipped:
            a.rect(x+65, y+10, 3, 3, GOLD)
            a.rect(x+68, y+13, 3, 3, GOLD)
            for d in range(3):
                a.rect(x+69+d*2, y+11-d*2, 3, 3, GOLD)
        if focus:
            a.rect(x+26, y+80, 28, 3, MINT)
    return bytes(a.buf)


def tiles(canvas):
    if len(canvas) != WIDTH*HEIGHT*4:
        raise ValueError("Wrong canvas size")
    for y in range(0, HEIGHT, 128):
        for x in range(0, WIDTH, 128):
            yield b''.join(canvas[i:i+512] for i in range(
                (y*WIDTH+x)*4, ((y+128)*WIDTH+x)*4, WIDTH*4))


def changes(old, new):
    """Emit changed rectangles only, one maximum per tile."""
    for i, tile in enumerate(tiles(new)):
        if old is None:
            yield i, tile, {}
            continue
        x, y = (i % 4)*512, (i // 4)*128
        left, top, right, bottom = 128, 128, 0, 0
        for j in range(128):
            offset = (y+j)*WIDTH*4+x
            row = tile[j*512:(j+1)*512]
            previous = old[offset:offset+512]
            if row != previous:
                diff = int.from_bytes(row, 'little') ^ int.from_bytes(previous, 'little')
                left = min(left, ((diff & -diff).bit_length()-1)//32)
                right = max(right, (diff.bit_length()+31)//32)
                top, bottom = min(top, j), j+1
        if bottom:
            data = b''.join(tile[j*512+left*4:j*512+right*4] for j in range(top, bottom))
            yield i, data, dict(x=left, y=top, w=right-left, h=bottom-top)
