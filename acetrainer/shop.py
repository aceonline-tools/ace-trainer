"""The shops of the city: where they stand, which one the cursor is on, going to a map with the warp shop, and buying an
access card in the window behind the game's `Cửa Hàng` button. Only reads the game; the pad does the clicking.

Places in memory were measured on the live client on 2026-12-30 and, for the objects, again on 2026-12-31 after an update. All of them are reached from
pointers in the exe, and the class of every object on the way is checked, so nothing is searched for.
"""
from __future__ import annotations

import math
import struct
from array import array
from typing import NamedTuple, Optional

from acetrainer.bag import ESC, MAIN, MAIN_SLOT, clean, count_of, tree
from acetrainer.flight import Stopped
from acetrainer.game import CHUNK, GameError, _is_address, _pointer, is_a, slot
from acetrainer.pad import on_popup

SCENE, SCENE_SLOT = b".?AVCSceneData@@\0", 0x11045E8
PERSON, PERSON_SLOT = b".?AVCCharacterChild@@\0", 0x11046B0
FRAMES, CITY = b".?AVCINFInterface@@\0", b".?AVCINFCityBase@@\0"
OBJECT, WARP, BAR = b".?AVCObjectChild@@\0", b".?AVCINFCityWarp@@\0", b".?AVCINFScrollBar@@\0"
OBJECTS = 896                           # in the scene: vector of some objects of the map. Each one leads to all others:
NEIGHBOURS, MOST = (8, 16), 5000        # in an object: the next and the previous one, else 0. At most so many
UNDER = 2296                            # in the character: the object under the cursor, renewed when the mouse moves
PLACE, KIND, BUILDING, OBJECT_SIZE = 80, 513, 516, 520      # in an object
SHOP = 9                                # the KIND of everything that opens a shop
MAIN_FRAMES, FRAMES_CITY = 32, 344      # pointers from the game's window manager to the city's windows
WINDOWS, OPEN = 64, 248                 # in them: std::map of the shop windows so far, record of the open building or 0
PILOT, MISSIONS = b".?AVCINFCharacterInfoExtend@@\0", b".?AVCINFMissionMain@@\0"
MAIN_COVERED = 2384                     # in the window manager: 1 while the bag, the settings or the friends are open
OTHERS = (424, PILOT, 2208), (640, MISSIONS, 176)           # other windows: pointer in it, class, where that one says it is open
RECORD_KIND, WARPING = 44, 5            # in the record, whose number is at 0: the kind of shop. 5 is the warp shop
WARP_BAR, WARP_MAPS = 184, 432          # in the warp shop: its scroll bar, vector of the maps
MAP_NAME, MAP_FEE, MAP_SIZE = 8, 48, 52         # in a map of it; its number is at 0
LIST, ROWS, FIRST, CHOSEN = 96, 124, 136, 160   # in the scroll bar: corners of the list on the screen, rows in view,
#                                                 the first one in view, the chosen one or -1

# The window behind `Cửa Hàng`, measured on 2026-12-31
CASH, HUB, BUTTON = b".?AVCINFCityCashShop@@\0", b".?AVCINFShopHub@@\0", b".?AVCINFImageBtn@@\0"
BOX = b".?AVCINFTextBox@@\0"
HUB_BUTTON, SPOT = 2600, 104            # in the game's window manager: the button. In a button: place and size
HUB_NUMBER, CASH_HUB = 9999, 64         # what the city calls the window while it is open, and where the window is in CASH
SEARCH, OFFERS, SHOWN = 176, 208, 232   # in it: the search box, vector of all it sells, and of those in the list now
PICKED, TILE, CATEGORY, UNDER_IT, ASKS, MANY, HUB_SIZE = 340, 344, 356, 368, 420, 424, 428    # the chosen one or -1; under
# the cursor: place in the list, line of the categories (both -1 for none), button; whether it asks to confirm, and how many
CART, FEWER, MORE, CONFIRM = 3, 12, 13, 15                      # its buttons
OFFER_SIZE, INFO, PAID, COST, SELLER, OWN, ENTRY = 144, 8, 16, 24, 80, 88, 96        # in what it sells: pointer to the item,
BY_ITEMS = 3                            # how it is paid (3: with items), how much, and three numbers of its price
TEXT = 784                              # in a text box: std::string
PRICES, PRICE_SIZE = 0x10DD470, 104     # in the exe: vector of the prices in items: shop, own number, item, how many, and
#                                         five times an item and its count

MIDDLE = {"all": (-332, -207), "search": (-274, -296), "tile": (-57, -181), "cart": (374, 285), "fewer": (-66, 47),
          "more": (34, 47), "confirm": (-38, 142)}              # pixels from the middle of the game window
ACROSS, PAGE, TILES = 3, 9, (181.5, 152)                        # tiles in a row and on a page, from one to the next
WORD = "auto"                                                   # finds the card
LETTERS, ERASE = {"a": 0x1E, "u": 0x16, "t": 0x14, "o": 0x18}, 0x0E

ACCESS, POINTS, PRICE = 9965201, 9931920, 2     # item numbers of the 3 hour card and of the SP Point; never pays more

NEAR = 80.0                             # metres from the end of the way to the warp shop, at most
HIGH = 5, 10, 2, 15                     # metres above the ground at which a part of a shop is pointed at
OPENING = 3.0                           # seconds for the shop to open after the click, and for its list to come
CLICKS = 3                              # on the entry, until the game shows it as chosen
TURNS = 60                              # of the wheel, or steps in the window behind `Cửa Hàng`
OPENS = 7                               # tries to open that; every third is Esc, for a window that is in the way
ARRIVES = 10.0                          # seconds for what was bought to be in the bag


class Maps(NamedTuple):
    """The list of the warp shop as it is on the screen."""
    maps: tuple                         # (number, name, fee)
    corners: tuple                      # left, top, right, bottom in pixels of the game window
    rows: int
    first: int
    chosen: int

    def spot(self, i):
        """Middle of an entry in pixels of the game window, or None if it is scrolled out of view."""
        row = i - self.first
        if not 0 <= row < self.rows:
            return None
        left, top, right, bottom = self.corners
        return (left + right) / 2, top + (bottom - top) * (row + 0.5) / self.rows


class Offer(NamedTuple):
    """The access card as it is sold."""
    index: int                          # among all that is sold
    count: int
    price: tuple                        # ((number of the item, how many), ...)

    def fair(self):
        return self.count == 1 and len(self.price) == 1 and self.price[0][0] == POINTS and 0 < self.price[0][1] <= PRICE


class Hub(NamedTuple):
    """The window behind `Cửa Hàng`."""
    card: Optional[Offer]               # None if it is not sold
    shown: tuple                        # indices of what is in the list now
    text: str                           # in the search box
    picked: int                         # index of the chosen one, or -1
    tile: int                           # under the cursor, or -1
    category: int                       # the same
    under: int                          # button under the cursor, or 0
    asks: bool                          # whether to buy
    many: int


class Shops:
    def __init__(self, mem):
        self.mem = mem
        self._base, self._size = mem.module()
        self._prices_at, self._searched = self._base + PRICES, False
        self._windows()

    def _at(self, address, name):
        found = _pointer(self.mem, address)
        if not is_a(self.mem, self._base, self._size, found, name):
            raise GameError(f"The game's {name[4:-3].decode()} is not at its known place.")
        return found

    def _windows(self):
        main = self._at(slot(self.mem, MAIN_SLOT, MAIN), MAIN)
        return self._at(self._at(main + MAIN_FRAMES, FRAMES) + FRAMES_CITY, CITY)

    def _building(self, address):
        """(number of the building, place) if this object opens a shop, else None."""
        if not is_a(self.mem, self._base, self._size, address, OBJECT):
            return None
        blob = self.mem.read(address, OBJECT_SIZE)
        place = struct.unpack_from("<3f", blob, PLACE)
        if blob[KIND] != SHOP or not all(map(math.isfinite, place)):
            return None
        return struct.unpack_from("<H", blob, BUILDING)[0], place

    def _vector(self, at, most):
        start, end = struct.unpack("<2Q", self.mem.read(at, 16))
        if not _is_address(start) or not 0 < end - start <= most * 8 or (end - start) % 8:
            return ()
        return struct.unpack(f"<{(end - start) // 8}Q", self.mem.read(start, end - start))

    def standing(self):
        """[(number of the building, place)] of everything on this map that opens a shop. A shop can have several."""
        some = self._vector(self._at(slot(self.mem, SCENE_SLOT, SCENE), SCENE) + OBJECTS, 2000)
        out, seen, todo = [], set(), list(some)
        while todo and len(seen) < MOST:
            address = todo.pop()
            if address in seen or not is_a(self.mem, self._base, self._size, address, OBJECT):
                continue
            seen.add(address)
            todo += [_pointer(self.mem, address + at) for at in NEIGHBOURS]
            found = self._building(address)
            if found:
                out.append(found)
        return out

    def pointed(self):
        """Number of the building whose shop a click would open now, else None."""
        found = self._building(_pointer(self.mem, self._at(slot(self.mem, PERSON_SLOT, PERSON), PERSON) + UNDER))
        return found and found[0]

    def open(self):
        """(number of the building, whether it is a warp shop) of the shop that is open, else None."""
        record = _pointer(self.mem, self._windows() + OPEN)
        if not _is_address(record):
            return None
        blob = self.mem.read(record, RECORD_KIND + 1)
        return struct.unpack_from("<I", blob)[0], blob[RECORD_KIND] == WARPING

    def covered(self):
        """Whether the bag, the settings, the friends, the character or the missions are open. They take the clicks that
        are meant for the ground, and the missions have buttons that cost DP."""
        main = self._at(slot(self.mem, MAIN_SLOT, MAIN), MAIN)
        marks = [main + MAIN_COVERED, *(self._at(main + at, name) + mark for at, name, mark in OTHERS)]
        shown = [struct.unpack("<i", self.mem.read(at, 4))[0] for at in marks]
        if any(v not in (0, 1) for v in shown):
            raise GameError("The game's windows are not laid out as expected.")
        return any(shown)

    def maps(self):
        """The Maps of the warp shop, or None if it is not open, or its list has not come yet."""
        shop = next((w for w in tree(self.mem, self._windows() + WINDOWS)
                     if is_a(self.mem, self._base, self._size, w, WARP)), None)
        if not shop or not (self.open() or (0, False))[1]:
            return None
        bar = self.mem.read(self._at(shop + WARP_BAR, BAR), CHOSEN + 4)
        corners = struct.unpack_from("<4i", bar, LIST)
        rows, first, chosen = (struct.unpack_from("<i", bar, at)[0] for at in (ROWS, FIRST, CHOSEN))
        maps = []
        for entry in self._vector(shop + WARP_MAPS, 500):
            if not _is_address(entry):
                return None
            blob = self.mem.read(entry, MAP_SIZE)
            maps.append((struct.unpack_from("<H", blob)[0], clean(blob[MAP_NAME:MAP_FEE].split(b"\0")[0]),
                         struct.unpack_from("<i", blob, MAP_FEE)[0]))
        if not maps:
            return None
        if not 1 <= rows <= 50 or not 0 <= first <= len(maps) or not -1 <= chosen < len(maps) \
                or not (corners[0] < corners[2] and corners[1] + 5 * rows < corners[3]):
            raise GameError("The warp shop is not laid out as expected, so nothing in it is clicked.")
        return Maps(tuple(maps), corners, rows, first, chosen)

    def button(self):
        """Middle of the `Cửa Hàng` button in pixels of the game window."""
        main = self._at(slot(self.mem, MAIN_SLOT, MAIN), MAIN)
        x, y, wide, high = struct.unpack("<4f", self.mem.read(self._at(main + HUB_BUTTON, BUTTON) + SPOT, 16))
        if not (x > 100 and y > 100 and 20 < wide < 150 and 20 < high < 150):
            raise GameError("The shop button is not where it should be, so it is not clicked.")
        return x + wide / 2, y + high / 2

    def _records(self, at, size, most):
        """The bytes of a vector of records, or nothing if it cannot be one."""
        start, end, room = struct.unpack("<3Q", self.mem.read(at, 24))
        if not _is_address(start) or not start < end <= room or end - start > most * size or (end - start) % size:
            return b""
        return self.mem.read(start, end - start)

    def _prices(self):
        """[(shop, own number, item, count, ((item, count), ...))] of all that is paid with items."""
        def look(at):
            try:
                blob = self._records(at, PRICE_SIZE, 5000)
            except GameError:
                return []
            out = []
            for i in range(0, len(blob), PRICE_SIZE):
                shop, own, item, count = struct.unpack_from("<3I4xQ", blob, i)
                if not (0 < shop < 100000 and own and item and 0 < count < 1 << 31):
                    return []
                paid = struct.iter_unpack("<I4xQ", blob[i + 24:i + PRICE_SIZE])
                out.append((shop, own, item, count, tuple(p for p in paid if p[0])))
            return out

        found = look(self._prices_at)
        if not found and not self._searched:            # the game was updated since
            self._searched = True
            size = self._size // 8 * 8
            image = array("Q", b"".join(self.mem.read(self._base + o, min(CHUNK, size - o)) for o in range(0, size, CHUNK)))
            for i, (start, end) in enumerate(zip(image, image[1:])):
                if _is_address(start) and start < end and (end - start) % PRICE_SIZE == 0:
                    found = look(self._base + 8 * i)
                    if any(item == ACCESS for _, _, item, *_ in found):
                        self._prices_at = self._base + 8 * i
                        break
                    found = []
        return found

    def hub(self):
        """The Hub, or None if it is not open, or has nothing to sell yet."""
        if (self.open() or (0,))[0] != HUB_NUMBER:
            return None
        cash = next((w for w in tree(self.mem, self._windows() + WINDOWS)
                     if is_a(self.mem, self._base, self._size, w, CASH)), None)
        if not cash:
            return None
        at = self._at(cash + CASH_HUB, HUB)
        goods = self._records(at + OFFERS, OFFER_SIZE, 5000)
        if not goods:
            return None
        cards = {(shop, own, entry): (count, paid) for entry, (shop, own, item, count, paid) in enumerate(self._prices())
                 if item == ACCESS}
        card = None
        for i in range(len(goods) // OFFER_SIZE):
            def field(o, i=i):
                return struct.unpack_from("<i", goods, OFFER_SIZE * i + o)[0]
            known = cards.get((field(SELLER), field(OWN), field(ENTRY))) if field(PAID) == BY_ITEMS else None
            info = known and struct.unpack_from("<Q", goods, OFFER_SIZE * i + INFO)[0]
            if known and _is_address(info) and struct.unpack("<I", self.mem.read(info, 4))[0] == ACCESS:
                offer = Offer(i, *known)
                if sum(count for _, count in offer.price) != field(COST):
                    raise GameError("The shop shows another price than its list, so nothing in it is clicked.")
                if card is None or offer.fair() and not card.fair():
                    card = offer
        blob, box = self.mem.read(at, HUB_SIZE), self._at(at + SEARCH, BOX)
        shown = self._records(at + SHOWN, 4, 5000)
        length, room = struct.unpack("<2Q", self.mem.read(box + TEXT + 16, 16))
        if not length <= room < 1000:
            raise GameError("The search box of the shop is not laid out as expected, so nothing in it is clicked.")
        text = self.mem.read(box + TEXT if room < 16 else _pointer(self.mem, box + TEXT), length)
        picked, tile, category, under, asks, many = (struct.unpack_from("<i", blob, o)[0] for o in
                                                     (PICKED, TILE, CATEGORY, UNDER_IT, ASKS, MANY))
        if asks not in (0, 1) or not -1 <= picked < len(goods) // OFFER_SIZE or not 0 <= under < 100:
            raise GameError("The shop window is not laid out as expected, so nothing in it is clicked.")
        return Hub(card, struct.unpack(f"<{len(shown) // 4}i", shown), text.decode("latin-1").lower(), picked, tile,
                   category, under, bool(asks), many)


class Warp:
    """Goes to a map with the warp shop, by clicking only what the game itself says is under the cursor.

    step() gives None while busy, then "done" (now the map should change), "unseen" (no part of the shop can be pointed
    at from here) or "failed". Raises GameError if the shop cannot be read, and Stopped if it does not go to that map.
    """

    def __init__(self, shops, target, end, now, note):
        """end: where the way ends, which is at the shop."""
        self.shops, self.target, self.end, self.note = shops, target, end, note
        self.due, self.doing, self.before = now + 0.3, self._look, None
        self.wrong, self.spots = set(), None
        self.clicks = self.turns = 0

    def step(self, view, pad, now):
        return None if now < self.due else self.doing(view, pad, now)

    def _wait(self, now, seconds, then):
        self.due, self.doing = now + seconds, then

    def _look(self, view, pad, now):
        """Point at the next part of the nearest shop, unless one is open already."""
        opened = self.shops.open()
        if opened and opened[1]:
            self.until = now + OPENING
            return self._wait(now, 0.0, self._choose)
        if opened:
            self.note(f"shop {opened[0]} is not the warp shop, closing it")
            self.wrong.add(opened[0])
            self.spots = None
            pad.tap(ESC)
            return self._wait(now, 1.0, self._look)
        if self.spots is None:
            near = {}
            for number, place in self.shops.standing():
                far = math.dist(place, self.end)
                if far <= NEAR and number not in self.wrong:
                    near.setdefault(number, []).append((far, place))
            self.spots = [(number, (x, y + more, z)) for number, parts in sorted(near.items(), key=lambda n: min(n[1]))
                          for more in HIGH for _, (x, y, z) in sorted(parts)]
        while self.spots:
            self.number, place = self.spots.pop(0)
            self.spot = view.project(place)
            if self.spot and 0.03 < self.spot[0] < 0.97 and 0.05 < self.spot[1] < 0.85 \
                    and not on_popup(self.spot, pad.size() or (1008, 729)):
                self._point(pad, 0.004)         # the game looks under the cursor only when it moves
                return self._wait(now, 0.05, self._settle)
        return "unseen"

    def _point(self, pad, aside=0.0):
        pad.cursor(2 * (self.spot[0] + aside) - 1, 2 * self.spot[1] - 1)

    def _settle(self, view, pad, now):
        self._point(pad)
        self._wait(now, 0.1, self._open)

    def _open(self, view, pad, now):
        if self.shops.pointed() != self.number:
            return self._wait(now, 0.0, self._look)
        self.note(f"clicking shop {self.number} at {self.spot[0]:.3f} {self.spot[1]:.3f}")
        pad.click(*self.spot)
        self.until = now + OPENING
        self._wait(now, 0.1, self._opened)

    def _opened(self, view, pad, now):
        if self.shops.open() or now > self.until:
            self._wait(now, 0.1, self._look)

    def _choose(self, view, pad, now):
        """Scroll until the entry is in view, and click it once."""
        maps = self.shops.maps()
        if not maps or maps != self.before:     # seen twice the same, so the list is complete and does not move
            self.before = maps
            if now > self.until:
                self.note("the list of the warp shop does not come" if not maps else "the warp shop keeps changing")
                return "failed"
            return self._wait(now, 0.15, self._choose)
        self.entry = next((i for i, m in enumerate(maps.maps) if m[0] == self.target), None)
        if self.entry is None:
            raise Stopped(f"The warp shop does not go to map {self.target}.")
        spot, size = maps.spot(self.entry), pad.size()
        if not size:
            raise GameError("The game window is not in front any more.")
        if spot is None:
            if self.turns >= TURNS:
                self.note("the warp shop does not scroll")
                return "failed"
            self.turns += 1
            left, top, right, bottom = maps.corners
            self.spot = (left + right) / 2 / size[0], (top + bottom) / 2 / size[1]
            self._point(pad)
            pad.wheel(1 if self.entry < maps.first else -1)
            self.until = now + OPENING
            return self._wait(now, 0.15, self._choose)
        self.spot = spot[0] / size[0], spot[1] / size[1]
        if not (0 < self.spot[0] < 1 and 0 < self.spot[1] < 1):
            raise Stopped("The warp shop sticks out of the game window. Make the window larger.")
        if self.clicks >= CLICKS:
            self.note(f"the entry was clicked {self.clicks} times and is not chosen")
            return "failed"
        self.clicks += 1
        pad.click(*self.spot)
        self._wait(now, 0.8, self._go)          # longer than a double click

    def _go(self, view, pad, now):
        """Double-click the entry, if the game shows it as the chosen one, in the same place as before."""
        maps = self.shops.maps()
        if not maps or maps._replace(chosen=self.before.chosen) != self.before or maps.chosen != self.entry:
            self.until = now + OPENING
            return self._wait(now, 0.0, self._choose if maps else self._look)
        number, name, fee = maps.maps[self.entry]
        self.note(f"going to map {number}, {name}, for {fee} at most")
        pad.click(*self.spot)
        self._wait(now, 0.1, self._again)

    def _again(self, view, pad, now):
        pad.click(*self.spot)
        return "done"


class Buy:
    """Buys one access card for SP Points in the window behind the `Cửa Hàng` button. It never pays with anything else.

    step() gives None while busy, then "bought" (it is in the bag) or "failed" (nothing was bought), both with the window
    closed. Raises GameError if something cannot be read, and Stopped if there is no point in trying again. Before each
    click the game has to say itself that the right thing is under the cursor. Once it has been told to buy (told), it is
    never told a second time, whatever the bag shows.
    """

    def __init__(self, shops, bag, now, note):
        self.shops, self.bag, self.note = shops, bag, note
        self.due, self.doing, self.until = now + 0.3, self._next, now + OPENING
        self.tries = self.opens = self.closes = self.misses = 0
        self.told, self.typing, self.before, self.result = False, False, "", None

    def step(self, pad, now):
        return None if now < self.due else self.doing(pad, now)

    def _wait(self, now, seconds, then):
        self.due, self.doing = now + seconds, then

    def _next(self, pad, now):
        """One step nearer to the question whether to buy exactly one card."""
        opened = self.shops.open()
        if not opened:
            return self._open(pad, now)
        if opened[0] != HUB_NUMBER:
            self.note(f"shop {opened[0]} is in the way, closing it")
            pad.tap(ESC)
            return self._step(now, 1.0)
        hub = self.shops.hub()
        if not hub or not hub.card:
            if now <= self.until:
                return self._wait(now, 0.2, self._next)
            if hub:
                raise Stopped("The shop does not sell the access card any more.")
            return self._fail(now, "the list of the shop does not come")
        if not hub.card.fair():
            raise Stopped(f"The access card no longer costs {PRICE} SP Points, so none was bought.")
        cost, points = hub.card.price[0][1], count_of(self.bag.items(), POINTS)
        if points < cost:
            raise Stopped(f"There are only {points} SP Points left, and an access card costs {cost}.")
        card, chosen = hub.card.index, hub.picked == hub.card.index
        if hub.asks and not chosen:
            pad.tap(ESC)
            return self._step(now, 0.6)
        if hub.asks and hub.many == 1:
            self.note(f"buying one access card for {cost} of {points} SP Points")
            return self._click(MIDDLE["confirm"], self._right, pad, now, self._buy)
        if hub.asks:
            less = hub.many > 1
            return self._click(MIDDLE["fewer" if less else "more"], lambda h: h.asks and h.under == (FEWER if less else MORE),
                               pad, now)
        if chosen:
            return self._click(MIDDLE["cart"], lambda h: h.picked == card and h.under == CART, pad, now)
        if card in hub.shown[:PAGE]:
            i = hub.shown.index(card)
            x, y = MIDDLE["tile"]
            return self._click((x + TILES[0] * (i % ACROSS), y + TILES[1] * (i // ACROSS)),
                               lambda h: h.tile == i and h.shown[i:i + 1] == (card,), pad, now)
        if hub.text == WORD:                    # it looks only in what is chosen on the left
            return self._click(MIDDLE["all"], lambda h: h.category == 0 and not h.asks, pad, now)
        if not self.typing or self.before == hub.text:          # the last key did nothing
            self.typing, self.before = True, None
            return self._click(MIDDLE["search"], lambda h: not h.asks and (h.tile, h.category, h.under) == (-1, -1, 0), pad, now)
        self.before = hub.text
        pad.tap(LETTERS[WORD[len(hub.text)]] if WORD.startswith(hub.text) else ERASE)
        self._step(now, 0.15)

    def _step(self, now, seconds):
        self.tries += 1
        if self.tries > TURNS:
            return self._fail(now, "the shop does not do what it should")
        self._wait(now, seconds, self._next)

    def _open(self, pad, now):
        self.opens += 1
        if self.opens > OPENS:
            return self._fail(now, "the shop does not open")
        self.typing, self.until = False, now + 1.2 + OPENING
        if self.opens % 3 == 0:
            pad.tap(ESC)
            return self._wait(now, 1.0, self._next)
        size, spot = self._size(pad), self.shops.button()
        self._point((spot[0] - size[0] / 2, spot[1] - size[1] / 2), size, pad)
        self._wait(now, 0.3, self._press_open)

    def _press_open(self, pad, now):
        if not self.shops.open():
            pad.click(*self.spot, 0.09)
        self._wait(now, 1.2, self._next)

    @staticmethod
    def _size(pad):
        size = pad.size()
        if not size:
            raise GameError("The game window is not in front any more.")
        return size

    def _point(self, place, size, pad):
        """place: pixels from the middle of the game window."""
        self.spot = 0.5 + place[0] / size[0], 0.5 + place[1] / size[1]
        if not (0 < self.spot[0] < 1 and 0 < self.spot[1] < 1):
            raise Stopped("The shop sticks out of the game window. Make the window larger.")
        pad.cursor(2 * self.spot[0] - 1, 2 * self.spot[1] - 1)

    def _click(self, place, right, pad, now, press=None):
        """Point now, and click a little later if right(hub) is true then."""
        self.tries += 1
        if self.tries > TURNS:
            return self._fail(now, "the shop does not do what it should")
        self._point(place, self._size(pad), pad)
        self.right = right
        self._wait(now, 0.3, press or self._press)

    def _over(self, pad, now):
        """Whether the right thing is under the cursor."""
        hub = self.shops.hub()
        if hub and self.right(hub):
            return True
        self.misses += 1
        if self.misses >= CLICKS:
            self._fail(now, f"not the right thing under the cursor in the shop: {hub and hub[3:]}")
        else:
            pad.cursor(0, -0.95)                # the game looks under the cursor only when it moves
            self._wait(now, 0.3, self._next)
        return False

    def _press(self, pad, now):
        if self._over(pad, now):
            pad.click(*self.spot, 0.09)
            self._wait(now, 0.5, self._next)

    @staticmethod
    def _right(hub):
        """The game asks whether to buy exactly one access card for the right price, and the cursor is on yes."""
        return bool(hub.asks and hub.under == CONFIRM and hub.many == 1 and hub.card and hub.card.fair()
                    and hub.picked == hub.card.index)

    def _buy(self, pad, now):
        if self._over(pad, now):
            self.had = count_of(self.bag.items(), ACCESS)
            pad.click(*self.spot, 0.09)
            self.told, self.until = True, now + ARRIVES
            self._wait(now, 0.3, self._arrive)

    def _arrive(self, pad, now):
        items = self.bag.items()
        if count_of(items, ACCESS) > self.had:
            self.note(f"bought an access card, {count_of(items, POINTS)} SP Points left")
            self.result = "bought"
            return self._wait(now, 0.5, self._close)
        if now > self.until:
            raise Stopped("The game was told to buy an access card, but none is in the bag. Look at it before you start again.")
        self._wait(now, 0.3, self._arrive)

    def _fail(self, now, why):
        self.note(why)
        self.result = "failed"
        self._wait(now, 0.0, self._close)

    def _close(self, pad, now):
        """Esc leaves the search box, the question and the window one after the other."""
        if self.closes >= OPENS or not self.shops.open():
            return self.result
        self.closes += 1
        pad.tap(ESC)
        self._wait(now, 0.6, self._close)
