"""The shops of the city: where they stand, which one the cursor is on, and going to a map with the warp shop. Only reads
the game; the pad does the clicking.

Places in memory were measured on the live client on 2026-12-30 and fit the 4.6 source. All of them are reached from
pointers in the exe, and the class of every object on the way is checked, so nothing is searched for.
"""
from __future__ import annotations

import math
import struct
from typing import NamedTuple

from acetrainer.bag import ESC, MAIN, MAIN_SLOT, clean, tree
from acetrainer.flight import Stopped
from acetrainer.game import GameError, _is_address, _pointer, is_a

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

NEAR = 80.0                             # metres from the end of the recorded way to the warp shop, at most
HIGH = 5, 10, 2, 15                     # metres above the ground at which a part of a shop is pointed at
OPENING = 3.0                           # seconds for the shop to open after the click, and for its list to come
CLICKS = 3                              # on the entry, until the game shows it as chosen
TURNS = 60                              # of the wheel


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


class Warp:
    """Goes to a map with the warp shop. It clicks only what the game itself says is under the cursor.

    step() gives None while busy, then "done" (now the map should change), "unseen" (no part of the shop can be pointed
    at from here) or "failed". Raises GameError if the shop cannot be read, and Stopped if it does not go to that map.
    """

    def __init__(self, shops, target, end, now, note):
        """end: where the recorded way ends, which is at the shop."""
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
            if self.spot and 0.03 < self.spot[0] < 0.97 and 0.05 < self.spot[1] < 0.85:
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
