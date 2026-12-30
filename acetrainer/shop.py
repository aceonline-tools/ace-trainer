"""The shops of the city: where they stand, which one the cursor is on, going to a map with the warp shop, and buying an
access card. Only reads the game; the pad does the clicking.

Places in memory were measured on the live client on 2026-12-30 and fit the 4.6 source. All of them are reached from
pointers in the exe, and the class of every object on the way is checked, so nothing is searched for.
"""
from __future__ import annotations

import math
import struct
from typing import NamedTuple

from acetrainer.bag import ESC, MAIN, MAIN_SLOT, clean, count_of, tree
from acetrainer.flight import Stopped
from acetrainer.game import GameError, _is_address, _pointer, is_a
from acetrainer.pad import on_popup

SCENE, SCENE_SLOT = b".?AVCSceneData@@\0", 0x10268F8
PERSON, PERSON_SLOT = b".?AVCCharacterChild@@\0", 0x10269C8
FRAMES, CITY = b".?AVCINFInterface@@\0", b".?AVCINFCityBase@@\0"
OBJECT, WARP, BAR = b".?AVCObjectChild@@\0", b".?AVCINFCityWarp@@\0", b".?AVCINFScrollBar@@\0"
OBJECTS = 896                           # in the scene: vector of the objects that do something
UNDER = 2176                            # in the character: the object under the cursor, renewed when the mouse moves
PLACE, KIND, BUILDING, OBJECT_SIZE = 80, 449, 452, 456      # in an object
SHOP = 9                                # the KIND of everything that opens a shop
MAIN_FRAMES, FRAMES_CITY = 32, 344      # pointers from the game's window manager to the city's windows
WINDOWS, OPEN = 64, 248                 # in them: std::map of the shop windows so far, record of the open building or 0
RECORD_KIND, WARPING = 44, 5            # in the record, whose number is at 0: the kind of shop. 5 is the warp shop
WARP_BAR, WARP_MAPS = 184, 432          # in the warp shop: its scroll bar, vector of the maps
MAP_NAME, MAP_FEE, MAP_SIZE = 8, 48, 52         # in a map of it; its number is at 0
LIST, ROWS, FIRST, CHOSEN = 96, 124, 136, 160   # in the scroll bar: corners of the list on the screen, rows in view,
#                                                 the first one in view, the chosen one or -1

EVENT, EVENT_BAR = b".?AVCINFCityInfinityShop@@\0", b".?AVCINFArenaScrollBar@@\0"         # sells for items, not for money
BUTTON, BOXES, BOX = b".?AVCINFImageBtn@@\0", b".?AVCINFWindow@@\0", b".?AVCINFMessageBox@@\0"
BOXES_SLOT, ASKING = 0x10269B8, 232     # in the exe: pointer to what shows questions. In it: vector of the open ones
TICK, EVENT_ROWS, TAB, PICKED, GOODS, BASKET = 112, 200, 224, 228, 272, 392     # in this shop: its tick, its scroll bar,
# the open tab, for each tab the chosen entry and a vector of the goods, what is to be bought: its own number, how many
TABS, GOOD_SIZE, PRICES = 5, 104, 24    # of the goods: the shop's number, their own, the item, how many; 5 times item, count
STEP, AREA, ROW, IN_VIEW = 140, 144, 38, 8      # in its scroll bar: rows scrolled, corners of the list. Pixels, rows
ASKED, TO_BUY = 64, 119                 # in a question: what it is about, then its corner and size. 119: buying from this shop
SPOT = 104                              # in a button: place and size

CARD_SHOP, CARD_CITY = 10019, 1051      # the only shop known to sell access cards, and its city
ACCESS, POINTS, PRICE = 9965201, 9931920, 2     # item numbers of the 3 hour card and of the SP Point; never pays more

NEAR = 80.0                             # metres from the end of the recorded way to the warp shop, at most
HIGH = 5, 10, 2, 15                     # metres above the ground at which a part of a shop is pointed at
OPENING = 3.0                           # seconds for the shop to open after the click, and for its list to come
CLICKS = 3                              # on the entry, until the game shows it as chosen
TURNS = 60                              # of the wheel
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


class Good(NamedTuple):
    uid: int
    number: int
    count: int
    price: tuple                        # ((number of the item, how many), ...)


class Goods(NamedTuple):
    """The card shop as it is on the screen, in pixels of the game window."""
    goods: tuple
    corners: tuple                      # of the list: left, top, right, bottom
    first: int                          # in view
    chosen: int                         # or -1
    tick: tuple
    basket: tuple                       # (uid, how many) to be bought by the tick

    def spot(self, i, more=False):
        """Middle of an entry, or of its arrow for one more. None if it is scrolled out of view."""
        row = i - self.first
        if not 0 <= row < IN_VIEW:
            return None
        left, top = self.corners[:2]
        return (left + 295, top + ROW * row + 5) if more else (left + 100, top + ROW * row + 15)


class Shops:
    def __init__(self, mem):
        self.mem = mem
        self._base, self._size = mem.module()
        self._windows()

    def _at(self, address, name):
        found = _pointer(self.mem, address)
        if not is_a(self.mem, self._base, self._size, found, name):
            raise GameError(f"The game's {name[4:-3].decode()} is not at its known place.")
        return found

    def _windows(self):
        main = self._at(self._base + MAIN_SLOT, MAIN)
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
        objects = self._vector(self._at(self._base + SCENE_SLOT, SCENE) + OBJECTS, 2000)
        return [found for found in map(self._building, objects) if found]

    def pointed(self):
        """Number of the building whose shop a click would open now, else None."""
        found = self._building(_pointer(self.mem, self._at(self._base + PERSON_SLOT, PERSON) + UNDER))
        return found and found[0]

    def open(self):
        """(number of the building, whether it is a warp shop) of the shop that is open, else None."""
        record = _pointer(self.mem, self._windows() + OPEN)
        if not _is_address(record):
            return None
        blob = self.mem.read(record, RECORD_KIND + 1)
        return struct.unpack_from("<I", blob)[0], blob[RECORD_KIND] == WARPING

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

    def goods(self, number):
        """The Goods of the shop with this number, or None if it is not open, or its list has not come yet."""
        shop = next((w for w in tree(self.mem, self._windows() + WINDOWS)
                     if is_a(self.mem, self._base, self._size, w, EVENT)), None)
        if not shop or (self.open() or (0,))[0] != number:
            return None
        blob = self.mem.read(shop, BASKET + 24)
        tab = struct.unpack_from("<i", blob, TAB)[0]
        if not 0 <= tab < TABS:
            raise GameError("The card shop is not laid out as expected, so nothing in it is clicked.")
        start, end = struct.unpack_from("<2Q", blob, GOODS + 24 * tab)
        if not _is_address(start) or not 0 < end - start <= 500 * GOOD_SIZE or (end - start) % GOOD_SIZE:
            return None
        found, goods = self.mem.read(start, end - start), []
        for at in range(0, len(found), GOOD_SIZE):
            shop_number, uid, item, count = struct.unpack_from("<3I4xQ", found, at)
            if shop_number != number:           # still those of another shop
                return None
            prices = struct.iter_unpack("<I4xQ", found[at + PRICES:at + GOOD_SIZE])
            goods.append(Good(uid, item, count, tuple(p for p in prices if p[0])))
        bar = self.mem.read(self._at(shop + EVENT_ROWS, EVENT_BAR), AREA + 16)
        first, corners = struct.unpack_from("<i", bar, STEP)[0], struct.unpack_from("<4i", bar, AREA)
        x, y, wide, high = struct.unpack("<4f", self.mem.read(self._at(shop + TICK, BUTTON) + SPOT, 16))
        left, top, right, bottom = corners
        if not 0 <= first < len(goods) or right - left != 309 or bottom - top != 296 \
                or not (left < x < right and bottom < y < bottom + 200 and 10 < wide < 80 and 10 < high < 80):
            raise GameError("The card shop is not laid out as expected, so nothing in it is clicked.")
        chosen = struct.unpack_from("<i", blob, PICKED + 4 * tab)[0]
        basket = struct.unpack_from("<I12xi", blob, BASKET)
        return Goods(tuple(goods), corners, first, chosen, (x + wide / 2, y + high / 2), basket)


    def question(self):
        """Where Yes is in the game's question whether to buy, in pixels of its window, or None if it does not ask that."""
        boxes = self._vector(self._at(self._base + BOXES_SLOT, BOXES) + ASKING, 50)
        if len(boxes) != 1 or not is_a(self.mem, self._base, self._size, boxes[0], BOX):
            return None
        about, x, y, wide, high = struct.unpack("<5i", self.mem.read(boxes[0] + ASKED, 20))
        if about != TO_BUY:
            return None
        if not (100 < wide < 800 and 60 < high < 400 and x > 0 and y > 0):
            raise GameError("The game's question is not laid out as expected, so it is not answered.")
        return x + wide // 2 - 30, y + high // 2 + 24


class _Visit:
    """Opens a shop, by clicking only what the game itself says is under the cursor."""
    name = ""

    def __init__(self, shops, end, now, note):
        """end: where the way ends, which is at the shop."""
        self.shops, self.end, self.note = shops, end, note
        self.due, self.doing, self.before = now + 0.3, self._look, None
        self.wrong, self.spots = set(), None
        self.clicks = self.turns = 0

    def _right(self, opened):
        """Whether the shop that is open is the one to use."""
        raise NotImplementedError

    def _may_be(self, number):
        return number not in self.wrong

    def _choose(self, view, pad, now):
        """The shop is open."""
        raise NotImplementedError

    def step(self, view, pad, now):
        return None if now < self.due else self.doing(view, pad, now)

    def _wait(self, now, seconds, then):
        self.due, self.doing = now + seconds, then

    def _look(self, view, pad, now):
        """Point at the next part of the nearest shop, unless one is open already."""
        opened = self.shops.open()
        if opened and self._right(opened):
            self.until = now + OPENING
            return self._wait(now, 0.0, self._choose)
        if opened:
            self.note(f"shop {opened[0]} is not the {self.name}, closing it")
            self.wrong.add(opened[0])
            self.spots = None
            pad.tap(ESC)
            return self._wait(now, 1.0, self._look)
        if self.spots is None:
            near = {}
            for number, place in self.shops.standing():
                far = math.dist(place, self.end)
                if far <= NEAR and self._may_be(number):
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


class Warp(_Visit):
    """Goes to a map with the warp shop.

    step() gives None while busy, then "done" (now the map should change), "unseen" (no part of the shop can be pointed
    at from here) or "failed". Raises GameError if the shop cannot be read, and Stopped if it does not go to that map.
    """
    name = "warp shop"

    def __init__(self, shops, target, *more):
        super().__init__(shops, *more)
        self.target = target

    def _right(self, opened):
        return opened[1]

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


class Buy(_Visit):
    """Buys one access card for SP Points in the shop that is open for that. It never pays with anything else.

    step() gives None while busy, then "bought" (it is in the bag), "unseen" or "failed" (nothing was bought).
    Raises GameError if something cannot be read, and Stopped if there is no point in trying again. Once the game has been
    told to buy, it is never told a second time, whatever the bag shows.
    """
    name = "card shop"

    def __init__(self, shops, bag, *more):
        super().__init__(shops, *more)
        self.bag, self.tries, self.asked = bag, 0, 1        # asked: clicks on its question

    def _right(self, opened):
        return opened[0] == CARD_SHOP

    def _may_be(self, number):
        return number == CARD_SHOP and number not in self.wrong

    def _click(self, spot, pad, now, then):
        """Point first and click later: the small arrows miss a click that comes too soon, or is too short."""
        size = pad.size()
        if not size:
            raise GameError("The game window is not in front any more.")
        self.spot = spot[0] / size[0], spot[1] / size[1]
        if not (0 < self.spot[0] < 1 and 0 < self.spot[1] < 1):
            raise Stopped("The card shop sticks out of the game window. Make the window larger.")
        self._point(pad)
        self.then = then
        self._wait(now, 0.3, self._press)

    def _press(self, view, pad, now):
        pad.click(*self.spot, 0.09)
        self._wait(now, 0.5, self.then)

    def _choose(self, view, pad, now):
        """One step nearer to exactly one card in the basket, then the tick."""
        goods = self.shops.goods(CARD_SHOP)
        if not goods or goods != self.before:   # seen twice the same, so the list is complete and does not move
            self.before = goods
            if now > self.until:
                self.note("the list of the card shop does not come" if not goods else "the card shop keeps changing")
                return "failed"
            return self._wait(now, 0.15, self._choose)
        entry = next((i for i, g in enumerate(goods.goods) if g.number == ACCESS), None)
        if entry is None:
            raise Stopped("The card shop does not sell the access card any more.")
        good, items = goods.goods[entry], self.bag.items()
        if [number for number, _ in good.price] != [POINTS] or good.price[0][1] > PRICE or good.count != 1:
            raise Stopped(f"The access card no longer costs {PRICE} SP Points, so none was bought.")
        if count_of(items, POINTS) < good.price[0][1]:
            raise Stopped(f"There are only {count_of(items, POINTS)} SP Points left, and an access card costs {good.price[0][1]}.")
        self.tries += 1
        self.until = now + OPENING
        spot = goods.spot(entry)
        if self.tries > TURNS:
            self.note(f"the card shop does not do what it should: {goods.chosen}, {goods.basket}")
            return "failed"
        if spot is None:
            size = pad.size() or (1008, 729)
            left, top, right, bottom = goods.corners
            self.spot = (left + right) / 2 / size[0], (top + bottom) / 2 / size[1]
            self._point(pad)
            pad.wheel(1 if entry < goods.first else -1)
            return self._wait(now, 0.2, self._choose)
        if goods.chosen != entry:
            return self._click(spot, pad, now, self._choose)
        if goods.basket == (good.uid, 1):
            self.had = count_of(items, ACCESS)
            self.note(f"one access card in the basket, for {good.price[0][1]} of {count_of(items, POINTS)} SP Points")
            return self._click(goods.tick, pad, now, self._ask)
        if goods.basket[1]:                     # not what was wanted, so close it and begin again
            self.note(f"the basket holds {goods.basket}, closing the shop")
            return "failed"
        self._click(goods.spot(entry, True), pad, now, self._choose)

    def _ask(self, view, pad, now):
        """The game asks whether to buy. Nothing is bought before that."""
        yes, goods = self.shops.question(), self.shops.goods(CARD_SHOP)
        if yes is None:
            if now > self.until:
                self.note("the game does not ask whether to buy")
                return "failed"
            return self._wait(now, 0.2, self._ask)
        if not goods or goods != self.before:
            self.note("the card shop has changed meanwhile")
            return "failed"
        self.until = now + ARRIVES
        self._click(yes, pad, now, self._arrive)

    def _arrive(self, view, pad, now):
        items = self.bag.items()
        if count_of(items, ACCESS) > self.had:
            self.note(f"bought an access card, {count_of(items, POINTS)} SP Points left")
            return "bought"
        yes = self.shops.question()
        if yes and self.asked < CLICKS:         # it is still asking, so it has not been told yet
            self.asked += 1
            return self._click(yes, pad, now, self._arrive)
        if now > self.until:
            raise Stopped("The game was told to buy an access card, but none is in the bag. Look at it before you start again.")
        self._wait(now, 0.3, self._arrive)
