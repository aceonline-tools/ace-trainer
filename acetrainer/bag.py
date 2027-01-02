"""What is in the bag, where its window is, and using an access card or putting on a weapon.

Only reads the game; the pad does the clicking.

Places in memory were measured on the live client on 2026-12-29 (spike/bag.py) and fit the 4.6 source: the ship points to
its store, which has maps of items; an item knows its cell, the bag window its corner, and its scroll bar the rows.
"""
from __future__ import annotations

import re
import struct
import threading
import time
import unicodedata
from typing import NamedTuple

from acetrainer.game import GameError, _is_address, _pointer, find_objects, is_a, slot

STORE, ITEM, WINDOW = b".?AVCStoreData@@\0", b".?AVCItemInfo@@\0", b".?AVCINFInvenItem@@\0"
MAIN, FRAME, BAR = b".?AVCINFGameMain@@\0", b".?AVCINFInvenExtend@@\0", b".?AVCINFArenaScrollBar@@\0"
MAIN_SLOT = 0x1199638                   # in the exe: pointer to the game's window manager
SHIP_STORE = 2824                       # in the ship: pointer to the store
MAPS = 56, 72                           # in the store: std::map, both of all items
UID, NUM, INFO, WEAR, COUNT, CELL, ITEM_SIZE = 16, 24, 32, 57, 64, 72, 80      # in an item
INFO_PLACE = 108                        # in what INFO points to: u8, the place it is worn at; 99: none
WEAPON_PLACES = 2, 4                    # such places: of what the left and the right button fire
MAIN_FRAME, SPI = 408, 168               # pointer from the game's window manager to the frame of the bag; in that: i32, the SPI
PORTAL = 7009210                        # item number of `Cổng Dịch Chuyển về Thành Phố`
SHOWN, CORNER = 88, 92                  # in the bag window
BAR_CORNER, ROWS, STEP = 104, 128, 140  # in its scroll bar: place on the screen, rows in view, rows scrolled

FIRST, ACROSS = 100, 10                 # number of the first cell, cells in a row
CELLS, PITCH = (25, 286), 32            # first cell from the window's corner, and from one cell to the next, in pixels
BAR_AT = 350, 286                       # the scroll bar from the window's corner
ALL, STARS = 7, 5                       # rows in view: on the tab with everything, and below the 2 rows of favourites

CARD = "vào map cho phép auto"          # in the name of every access card, whatever its duration

WP_BOX = re.compile(r"Hộp\s*(\d+)\s*WP", re.IGNORECASE)

OPENS = 3                               # tries to open the bag; the last begins with Esc, in case a chat takes the I key
CLICKS = 3                              # double clicks on an item
TURNS = 40                              # turns of the wheel
SEARCH = 60.0                           # seconds to find the bag window
I, ESC = 0x17, 0x01


class Item(NamedTuple):
    uid: int
    number: int
    cell: int
    worn: bool
    name: str
    count: int = 1                          # for a weapon its shots
    place: int = 99                         # where it is worn, if it can be


class Window(NamedTuple):
    shown: bool
    x: int
    y: int
    rows: int
    step: int

    def spot(self, cell):
        """Middle of a cell in pixels of the game window, or None if it is scrolled out of view."""
        row, column = divmod(cell - FIRST, ACROSS)
        row -= self.step
        if not 0 <= row < self.rows:
            return None
        return (self.x + CELLS[0] + PITCH * column + PITCH // 2,
                self.y + CELLS[1] + PITCH * (row + ALL - self.rows) + PITCH // 2)


def clean(raw):
    """A name as the game shows it, without its colour codes."""
    text = unicodedata.normalize("NFC", raw.decode("cp1258", "replace"))
    return re.sub(r"\\[a-zA-Z]", "", text).strip()


def cards_in(items):
    """The access cards that can be used, from the first cell on."""
    return sorted((i for i in items if not i.worn and i.cell >= FIRST and CARD in i.name.casefold()), key=lambda i: i.cell)


def count_of(items, number):
    """How many of this item are in the bag, in all its cells."""
    return sum(i.count for i in items if i.number == number and not i.worn and i.cell >= FIRST)


def wp_in(items):
    """The WP in all boxes of it: each has its amount in the name."""
    boxes = ((WP_BOX.fullmatch(i.name.strip()), i) for i in items if not i.worn and i.cell >= FIRST)
    return sum(int(box[1]) * i.count for box, i in boxes if box)


def weapons_in(items):
    """The weapons that could be put on, from the first cell on."""
    return tuple(sorted((i for i in items if not i.worn and i.cell >= FIRST and i.place in WEAPON_PLACES),
                        key=lambda i: i.cell))


def card_worn(items):
    """A worn card takes no cell of the bag. Its time runs only while it is worn."""
    return any((i.worn or i.cell < FIRST) and CARD in i.name.casefold() for i in items)


def tree(mem, at):
    """The values of a std::map of pointers."""
    head, size = struct.unpack("<2Q", mem.read(at, 16))
    if not _is_address(head) or not 0 < size < 5000:
        return
    seen, todo = {head}, [_pointer(mem, head + 8)]
    while todo and len(seen) <= size:
        node = todo.pop()
        if node in seen or not _is_address(node):
            continue
        seen.add(node)
        blob = mem.read(node, 48)
        if blob[25]:                            # the end of a branch
            continue
        todo += struct.unpack_from("<Q8xQ", blob)
        value = struct.unpack_from("<Q", blob, 40)[0]
        if _is_address(value):
            yield value


class Bag:
    def __init__(self, mem, ship):
        self.mem, self._kinds = mem, {}
        self._base, self._size = mem.module()
        self._vtable = self._window = self._bar = None
        self._search, self._found = None, []
        known = _pointer(mem, ship + SHIP_STORE)
        others = struct.unpack("<8192Q", mem.read(ship, 0x10000)) if not self._is(known, STORE) else ()
        self._store = next((p for p in (known, *others) if self._is(p, STORE)), None)
        if not self._store:
            raise GameError("The bag was not found in the game.")

    def _is(self, address, name):
        return is_a(self.mem, self._base, self._size, address, name)

    # the items
    def items(self):
        found = {}
        for at in MAPS:
            for address in tree(self.mem, self._store + at):
                blob = self.mem.read(address, ITEM_SIZE)
                if self._vtable is None and self._is(address, ITEM):
                    self._vtable = blob[:8]
                if blob[:8] != self._vtable:
                    continue
                number, info = struct.unpack_from("<I4xQ", blob, NUM)
                uid = struct.unpack_from("<Q", blob, UID)[0]
                name, place = self._kind(number, info)
                found[uid] = Item(uid, number, struct.unpack_from("<i", blob, CELL)[0], blob[WEAR] != 0,
                                  name, struct.unpack_from("<i", blob, COUNT)[0], place)
        if not found:
            raise GameError("The bag cannot be read.")
        return list(found.values())

    def _kind(self, number, info):
        """(name, place it is worn at) of all items with this number."""
        if number not in self._kinds and _is_address(info):
            blob = self.mem.read(info, 256)
            self._kinds[number] = clean(max(re.split(rb"[\x00-\x1f]+", blob), key=len)), blob[INFO_PLACE]
        return self._kinds.get(number, ("", 99))

    def spi(self):
        """The money in the bag."""
        main = _pointer(self.mem, slot(self.mem, MAIN_SLOT, MAIN))
        frame = _pointer(self.mem, main + MAIN_FRAME) if self._is(main, MAIN) else 0
        if not self._is(frame, FRAME):
            raise GameError("The SPI is not at its known place.")
        return struct.unpack("<i", self.mem.read(frame + SPI, 4))[0]

    # the window
    def window(self):
        """The bag Window, or None while it is being looked for. Raises GameError if it is not as expected."""
        if self._window is None or not self._is(self._window, WINDOW) or not self._is(self._bar, BAR):
            self._window = self._look()
            if self._window is None:
                return None
        for _ in range(3):                  # its parts may be read while it is being moved
            window = self._read_window()
            if window:
                return window
            time.sleep(0.03)
        raise GameError("The bag window is not laid out as expected, so nothing in it is clicked.")

    def _read_window(self):
        shown, x, y = struct.unpack("<3i", self.mem.read(self._window + SHOWN, 12))
        bar = self.mem.read(self._bar, STEP + 4)
        corner = struct.unpack_from("<2f", bar, BAR_CORNER)
        rows, step = (struct.unpack_from("<i", bar, at)[0] for at in (ROWS, STEP))
        if rows not in (ALL, STARS) or not 0 <= step < 500 or shown not in (0, 1) \
                or max(abs(c - at - more) for c, at, more in zip(corner, (x, y), BAR_AT)) > 1:
            return None
        return Window(bool(shown), x, y, rows, step)

    def _look(self):
        """Along the game's own pointers, else by a search on another thread, as that takes long."""
        for window in [w for frame in self._inside(_pointer(self.mem, slot(self.mem, MAIN_SLOT, MAIN)), MAIN, FRAME, 0x4000)
                       for w in self._inside(frame, FRAME, WINDOW, 0x2000)] + self._found:
            bars = self._inside(window, WINDOW, BAR, 0x400)
            if bars:
                self._bar = bars[0]
                return window
        if self._search is None or not self._search.is_alive() and not self._found:
            self._search = threading.Thread(target=self._find, name="bag", daemon=True)
            self._search.start()
        return None

    def _inside(self, address, name, wanted, size):
        """Pointers to objects of the wanted class inside this object."""
        if not self._is(address, name):
            return []
        inside = struct.unpack(f"<{size // 8}Q", self.mem.read(address, size))
        return [p for p in dict.fromkeys(inside) if self._is(p, wanted)]

    def _find(self):
        try:
            for found in find_objects(self.mem, WINDOW, MAIN_SLOT):
                if found:
                    self._found = found
                    return
        except Exception:                       # the game was closed, or has no such window
            pass
        time.sleep(2)                           # not again at once


class _Use:
    """Opens the bag, scrolls to an item in whatever cell it is, double-clicks it, and looks whether it worked.

    step() gives None while busy, then "used", "worn" (it is already), "none" (not in the bag) or "failed".
    Raises GameError if the bag cannot be read.
    """

    SURE = 4                                # seconds to see whether the double click worked

    def _worn(self, items):
        """True if there is nothing to do."""
        raise NotImplementedError

    def _wanted(self, items):
        """The items it may be, the best first."""
        raise NotImplementedError

    def _missed(self, before, items):
        """An item that the double click hit instead, or None."""
        raise NotImplementedError

    def __init__(self, bag, now, note):
        self.bag, self.note, self.due, self.until = bag, note, now + 0.5, now + SEARCH
        self.doing, self.found, self.result = self._open, None, None
        self.opens = self.clicks = self.turns = 0

    def step(self, pad, now):
        return None if now < self.due else self.doing(pad, now)

    def _wait(self, now, seconds, then):
        self.due, self.doing = now + seconds, then

    def _open(self, pad, now):
        items = self.bag.items()
        if self._worn(items):
            return self._end(now, "worn")
        if not self._wanted(items):
            return self._end(now, "none")
        window = self.bag.window()
        if window is None:
            if now > self.until:
                raise GameError("The bag window was not found in the game.")
        elif window.shown:
            self._wait(now, 0.3, self._go)
        elif self.opens >= OPENS:
            self.note("the bag did not open")
            return self._end(now, "failed")
        elif self.opens == OPENS - 1:
            pad.tap(ESC)
            self._wait(now, 1.0, self._press)
        else:
            self._press(pad, now)

    def _press(self, pad, now):
        self.opens += 1
        pad.tap(I)
        self._wait(now, 1.5, self._open)

    def _go(self, pad, now):
        """Scroll until the item is in view, then click it."""
        items = self.bag.items()
        window, wanted = self.bag.window(), self._wanted(items)
        if not wanted:
            return self._end(now, "none")
        if not window or not window.shown:
            return self._wait(now, 0.5, self._open)
        item, size = wanted[0], pad.size()
        if not size:
            raise GameError("The game window is not in front any more.")
        spot = window.spot(item.cell)
        if spot is None:
            if self.turns >= TURNS:
                self.note("the bag does not scroll")
                return self._end(now, "failed")
            self.turns += 1
            self._point(pad, size, (window.x + 185, window.y + 400))
            pad.wheel(1 if (item.cell - FIRST) // ACROSS < window.step else -1)
            return self._wait(now, 0.15, self._go)
        if not (0 < spot[0] < size[0] and 0 < spot[1] < size[1]):
            raise GameError("The bag window sticks out of the game window. Move it so that all cells can be seen.")
        if (item.uid, item.cell, window) != self.found:     # seen twice in the same place, so nothing is moving
            self.found = item.uid, item.cell, window
            return self._wait(now, 0.3, self._go)
        self.clicks, self.before = self.clicks + 1, items
        self.note(f"{item.name}, cell {item.cell - FIRST + 1}, number {item.uid}, {len(wanted)} in the bag")
        pad.click(spot[0] / size[0], spot[1] / size[1])
        self._wait(now, 0.1, self._again)

    @staticmethod
    def _point(pad, size, spot):
        pad.cursor(*(2 * at / whole - 1 for at, whole in zip(spot, size)))
        time.sleep(0.04)                        # the game first has to see the cursor there

    def _again(self, pad, now):
        _, cell, window = self.found
        spot, size = window.spot(cell), pad.size()
        if size:
            pad.click(spot[0] / size[0], spot[1] / size[1])
        self.sure = now + self.SURE
        self._wait(now, 0.3, self._check)

    def _check(self, pad, now):
        items = self.bag.items()
        item = next((i for i in items if i.uid == self.found[0]), None)
        if self._worn(items) or item not in self._wanted(items):
            self.note(f"it is now {'gone' if item is None else 'worn' if item.worn else 'elsewhere'}")
            return self._end(now, "used")
        other = self._missed(self.before, items)
        if other:                               # the cells are not where they should be: never click a second time
            raise GameError(f"The double click hit another item ({other.name}) instead of {item.name}.")
        if now > self.sure:
            self.note(f"double click {self.clicks}: it is still there")
            if self.clicks >= CLICKS:
                return self._end(now, "failed")
            self._wait(now, 0.0, self._go)

    def _end(self, now, result):
        self.result, self.closes = result, 0
        self._wait(now, 0.5, self._close)

    def _close(self, pad, now):
        """Esc closes it, as the player does; if not, the I key."""
        window = self.bag.window()
        if not window or not window.shown or self.closes >= 3:
            return self.result
        pad.tap(I if self.closes else ESC)
        self.closes += 1
        self._wait(now, 1.0, self._close)


class UseCard(_Use):
    """An access card."""

    def _worn(self, items):
        return card_worn(items)

    def _wanted(self, items):
        return cards_in(items)

    def _missed(self, before, items):
        kept = {(i.uid, i.worn, i.count) for i in items}
        return next((i for i in before if (i.uid, i.worn, i.count) not in kept), None)


class Wear(_Use):
    """The weapon with this uid. What is worn at its place goes into the bag."""

    def __init__(self, uid, *more):
        super().__init__(*more)
        self.uid = uid

    def _worn(self, items):
        return any(i.uid == self.uid and i.worn for i in items)

    def _wanted(self, items):
        return [i for i in items if i.uid == self.uid and not i.worn and i.cell >= FIRST]

    def _missed(self, before, items):
        """By what is worn only, as the pet may use something from the bag at any time."""
        worn, item = {i.uid: i.worn for i in items}, next(i for i in items if i.uid == self.uid)
        return next((i for i in before if i.place != item.place and worn.get(i.uid, i.worn) != i.worn), None)


class UsePortal(_Use):
    """The portal item that leads to the city. "used" once there is one less. The map changes a little later."""
    SURE = 8

    def __init__(self, *more):
        super().__init__(*more)
        self.had = None

    def _count(self, items):
        return count_of(items, PORTAL)

    def _worn(self, items):
        self.had = self._count(items) if self.had is None else self.had
        return self._count(items) < self.had

    def _wanted(self, items):
        return sorted((i for i in items if i.number == PORTAL and not i.worn and i.cell >= FIRST), key=lambda i: i.cell)

    def _missed(self, before, items):
        """Not known, as the pet may use something from the bag at any time."""
