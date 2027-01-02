"""The warehouse of the city: opening it past a crowd, and putting SPI into the warehouse of every character.

Only reads the game; the pad does the clicking and typing. Measured on the live client on 2027-01-01. Before each click and
each key that matters, the game has to say itself that the right thing is there.
"""
from __future__ import annotations

import struct
from typing import NamedTuple, Optional

from acetrainer.bag import ESC, tree
from acetrainer.game import GameError, _is_address, _pointer, is_a
from acetrainer.lookout import down, heading, wrap
from acetrainer.pad import on_popup
from acetrainer.questions import KIND, QUIT, Questions
from acetrainer.shop import BOX, ERASE, TEXT, WINDOWS

STORES = 9007, 9107                     # numbers of the warehouse in BCU and ANI
STORE, IMAGE = b".?AVCINFCityStore@@\0", b".?AVCINFImageEx@@\0"
STORE_SPI, STORE_BACK, STORE_DONE, STORE_TAB = 128, 144, 264, 932       # in its window: SPI of the open tab, pointer to its
#                                         picture, 1 once the list of the tab has come, number of the open tab
IMAGE_AT = 88                           # in a picture: two floats, where it was drawn
TABS, TAB, NEXT_TAB = 4, (63, 27), 87.25        # one for each character; middle of the first from there; from one to the next
SPI_FIELD = 100, 538                    # from the corner of the bag window: its SPI. A click asks how much to put in
ASKED, FIELD = 45, 1784                 # in a question: its kind, which is ASKED for that one; pointer to its text field
ENTER, DIGITS = 0x1C, (0x0B, *range(0x02, 0x0B))        # scan codes of Enter, and of 0 to 9

MOST, FEE = 2_000_000_000, 30           # SPI that fit into the bag, and into each warehouse; what the game takes each time
FULL = 1_900_000_000                    # in the bag: time to go
KEEP = 50_000_000                       # stay in the bag, for the warp shop, repairs and ammunition
LEAST = 1_000_000                       # not worth a deposit below this

VIEWS = (38, 0), (50, 0), (38, 50), (38, -50), (25, 0)          # degrees down, and aside of the clerk, to look at it from
HIGH, ASIDE = (10, 13, 16, 7, 19, 4), (0, 0.012, -0.012, 0.024, -0.024)         # metres above its feet; shares of the window
REACH = 50.0                            # metres from which the game takes a click on a clerk
CLICKS = 3                              # from one view
OPENS = 1.5                             # seconds for the window to come
TRIES = 3                               # of anything in the window
ANSWER = 10.0                           # seconds for the SPI to be moved


class Store(NamedTuple):
    """The warehouse window while it is open."""
    tab: int
    spi: int
    done: bool                          # the list of this tab has come
    corner: tuple                       # in pixels of the game window


class Vault:
    """Reads the warehouse window and its question."""

    def __init__(self, shops, bag):
        self.mem, self.shops, self.bag = shops.mem, shops, bag
        self._base, self._size = self.mem.module()
        self._questions = Questions(self.mem)

    def _is(self, address, name):
        return is_a(self.mem, self._base, self._size, address, name)

    def spi(self):
        return self.bag.spi()

    def corner(self):
        """Of the bag window, or None if it is not open."""
        window = self.bag.window()
        return (window.x, window.y) if window and window.shown else None

    def store(self):
        """The Store, or None if it is not open."""
        if (self.shops.open() or (0,))[0] not in STORES:
            return None
        window = next((w for w in tree(self.mem, self.shops._windows() + WINDOWS) if self._is(w, STORE)), None)
        if not window:
            return None
        blob = self.mem.read(window, STORE_TAB + 4)
        spi, back = struct.unpack_from("<i", blob, STORE_SPI)[0], struct.unpack_from("<Q", blob, STORE_BACK)[0]
        done, tab = (struct.unpack_from("<i", blob, at)[0] for at in (STORE_DONE, STORE_TAB))
        if not self._is(back, IMAGE) or not 0 <= spi <= MOST or done not in (0, 1) or not 0 <= tab < 20:
            raise GameError("The warehouse is not laid out as expected.")
        return Store(tab, spi, bool(done), struct.unpack("<2f", self.mem.read(back + IMAGE_AT, 8)))

    def other(self):
        """The kind of the question on top, if it is not how much to put in, else None."""
        question = self._questions.open()
        kind = question and struct.unpack("<i", self.mem.read(question + KIND, 4))[0]
        return None if kind == ASKED else kind

    def asked(self):
        """What is typed in the question how much to put in. None: it is not open. Raises GameError for another question."""
        question = self._questions.open()
        if question is None:
            return None
        if struct.unpack("<i", self.mem.read(question + KIND, 4))[0] != ASKED:
            raise GameError("The game asks something else.")
        field = _pointer(self.mem, question + FIELD)
        if not self._is(field, BOX):
            raise GameError("The question of the warehouse is not laid out as expected.")
        blob = self.mem.read(field + TEXT, 32)
        size, room = struct.unpack_from("<2Q", blob, 16)
        if size > 30:
            raise GameError("The question of the warehouse is not laid out as expected.")
        at = struct.unpack_from("<Q", blob)[0]
        raw = blob[:size] if room < 16 else self.mem.read(at, size) if _is_address(at) else b"?"
        return raw.decode("ascii", "replace")


class Enter:
    """Opens the shop with one of these numbers, past the players who stand in front of it: a click on a player, or near one,
    goes to the player. So it looks for a place where the game says that the clerk is under the cursor, from several sides.

    step() gives None while busy, then "open" or "unseen".
    """

    def __init__(self, shops, numbers, lookout, now, note):
        self.shops, self.numbers, self.lookout, self.note = shops, numbers, lookout, note
        self.due, self.doing, self.views = now + 0.3, self._look, list(VIEWS)
        self.view = self.spots = None
        self.clicks = self.closed = 0

    def step(self, state, view, pad, now):
        return None if now < self.due else self.doing(state, view, pad, now)

    def _wait(self, now, seconds, then):
        self.due, self.doing = now + seconds, then

    def _look(self, state, view, pad, now):
        """Point at the next place."""
        opened = self.shops.open()
        if opened and opened[0] in self.numbers:
            return "open"
        if opened:
            self.closed += 1
            if self.closed > TRIES:
                return "unseen"
            pad.tap(ESC)
            return self._wait(now, 1.0, self._look)
        if self.view is None:
            if not self.views:
                return "unseen"
            clerks = sorted((p for n, p in self.shops.standing() if n in self.numbers), key=lambda p: _far(p, state.pos))
            clerks = [p for p in clerks if _far(p, state.pos) < REACH]
            if not clerks:
                self.note("no clerk of the warehouse is near enough")
                return "unseen"
            (self.tilt, aside), self.view, self.clicks = self.views.pop(0), clerks[0], 0
            x, _, z = clerks[0]
            self.wanted = heading(x - state.pos[0], z - state.pos[2]) + aside
            self.spots = [(p, high, more) for high in HIGH for p in clerks for more in ASIDE]
            return self._wait(now, 0.0, self._turn)
        while self.spots and self.clicks < CLICKS:
            (x, y, z), high, more = self.spots.pop(0)
            spot = view.project((x, y + high, z))
            if spot and 0.03 < spot[0] + more < 0.97 and 0.05 < spot[1] < 0.85:
                self.spot = spot[0] + more, spot[1]
                if on_popup(self.spot, pad.size() or (1008, 729)):
                    continue
                self._point(pad, 0.004)         # the game looks under the cursor only when it moves
                return self._wait(now, 0.03, self._settle)
        self.view = None

    def _turn(self, state, view, pad, now):
        if self.lookout.tilt(self.tilt - down(view), view, pad, now) \
                and self.lookout.turn(wrap(self.wanted - heading(view.m[2], view.m[10])), view, pad, now):
            self._wait(now, 0.1, self._look)

    def _point(self, pad, aside=0.0):
        pad.cursor(2 * (self.spot[0] + aside) - 1, 2 * self.spot[1] - 1)

    def _settle(self, state, view, pad, now):
        self._point(pad)
        self._wait(now, 0.1, self._click)

    def _click(self, state, view, pad, now):
        if self.shops.pointed() not in self.numbers:
            return self._wait(now, 0.0, self._look)
        self.clicks += 1
        pad.click(*self.spot, 0.09)
        self.until = now + OPENS
        self._wait(now, 0.1, self._opened)

    def _opened(self, state, view, pad, now):
        if self.shops.open() or now > self.until:
            self._wait(now, 0.1, self._look)


def _far(a, b):
    return sum((p - q) ** 2 for p, q in zip(a, b)) ** 0.5


class Deposit:
    """Puts the SPI of the bag into the warehouses of all characters, each up to what it holds. The warehouse is open.

    step() gives None while busy, then "done" or "failed", both with the window closed. moved: SPI put in. room: what still fits
    into those that can be opened. Once the game was told to take an amount (told), it is not told again before that is settled.
    """

    def __init__(self, vault, now, note):
        self.vault, self.note = vault, note
        self.due, self.doing = now + 0.5, self._tab
        self.tab = self.moved = self.room = 0
        self.tries = self.closes = 0
        self.seen = self.result = None
        self.told = False
        self.kind, self.presses = None, 0       # of another question in the way, and Esc for it

    def step(self, pad, now):
        if now < self.due or not self.told and self.result is None and self._in_the_way(pad, now):
            return None
        return self.doing(pad, now)

    def _in_the_way(self, pad, now):
        """Close another question, such as the summons to a war, which can come at any time. It is never answered."""
        kind = self.vault.other()
        if kind is None:
            if self.presses:
                self.note(f"closed another question of the game, kind {self.kind}")
            self.presses = 0
            return False
        if kind == QUIT or self.presses >= TRIES:
            raise GameError(f"The game asks something else, kind {kind}.")
        self.kind, self.presses = kind, self.presses + 1
        pad.tap(ESC)
        self.due = now + 0.8
        return True

    def _wait(self, now, seconds, then):
        self.due, self.doing = now + seconds, then

    def _store(self):
        store = self.vault.store()
        if store is None:
            raise GameError("The warehouse was closed.")
        return store

    def _press(self, pad, spot):
        """Left click at a place in pixels."""
        size = pad.size()
        if not size:
            raise GameError("The game window is not in front any more.")
        x, y = spot[0] / size[0], spot[1] / size[1]
        if not (0 < x < 1 and 0 < y < 1):
            raise GameError("The warehouse sticks out of the game window. Make the window larger.")
        pad.click(x, y, 0.09)

    def _next(self, now):
        self.tab, self.tries, self.seen = self.tab + 1, 0, None
        self._wait(now, 0.2, self._tab)

    def _tab(self, pad, now):
        """The next character's warehouse."""
        if self.tab >= TABS:
            return self._end(now, "done")
        store = self._store()
        if store.tab != self.tab:
            if self.tries >= TRIES:
                self.note(f"warehouse {self.tab + 1} does not open, leaving it out")
                return self._next(now)
            self.tries += 1
            self._press(pad, (store.corner[0] + TAB[0] + NEXT_TAB * self.tab, store.corner[1] + TAB[1]))
            return self._wait(now, 1.5, self._tab)
        if not store.done or store != self.seen:        # seen twice the same, so all of it has come
            self.seen = store
            return self._wait(now, 0.6, self._tab)
        room = MOST - store.spi
        self.amount = min(room, self.vault.spi() - KEEP - FEE)
        if self.amount < LEAST:
            self.room += max(0, room)
            return self._next(now)
        self.tries = 0
        self._ask(pad, now)

    def _ask(self, pad, now):
        if self.vault.asked() is not None:
            return self._type(pad, now)
        if self.tries >= TRIES:
            raise GameError("The warehouse does not ask how much to put in.")
        corner = self.vault.corner()
        if corner is None:
            raise GameError("The bag is not open beside the warehouse.")
        self.tries += 1
        self._press(pad, (corner[0] + SPI_FIELD[0], corner[1] + SPI_FIELD[1]))
        self.keys = 0
        self._wait(now, 0.6, self._ask)

    def _type(self, pad, now):
        """One key nearer to the amount."""
        text, wanted = self.vault.asked(), str(self.amount)
        if text is None:
            return self._wait(now, 0.2, self._ask)
        if text == wanted:
            return self._wait(now, 0.3, self._tell)
        self.keys += 1
        if self.keys > 60:
            raise GameError("The amount cannot be typed into the question of the warehouse.")
        pad.tap(DIGITS[int(wanted[len(text)])] if wanted.startswith(text) else ERASE)
        self._wait(now, 0.08, self._type)

    def _tell(self, pad, now):
        store = self._store()
        if self.vault.asked() != str(self.amount) or store != self.seen:
            return self._wait(now, 0.2, self._type)
        self.before, self.told, self.until = self.vault.spi(), True, now + ANSWER
        pad.tap(ENTER)
        self._wait(now, 0.3, self._moved)

    def _moved(self, pad, now):
        store = self._store()
        if store.spi >= self.seen.spi + self.amount and self.vault.spi() < self.before:
            self.told, self.moved = False, self.moved + self.amount
            self.note(f"put {self.amount:,} SPI into warehouse {self.tab + 1}, now {store.spi:,}")
            self.room += MOST - store.spi
            return self._next(now)
        if now > self.until:
            self.note(f"the game was told to put {self.amount:,} SPI into warehouse {self.tab + 1}, but it did not move")
            return self._end(now, "failed")
        self._wait(now, 0.2, self._moved)

    def _end(self, now, result):
        self.result = result
        self._wait(now, 0.3, self._close)

    def _close(self, pad, now):
        """Esc leaves the question and the window, one after the other."""
        if self.closes >= 5 or not self.vault.shops.open():
            return self.result
        self.closes += 1
        pad.tap(ESC)
        self._wait(now, 0.8, self._close)
