"""City trips the player recorded, and the street map made from them."""
from __future__ import annotations

import heapq
import json
import math
import os
import time
from collections import defaultdict
from pathlib import Path
from typing import NamedTuple

from acetrainer.route import RouteError

CITIES = (1051, 1052)
SPACING = 5.0           # metres between street points
JOIN, LEVEL = 10.0, 10.0        # ways this close, and this close in height, are joined
KEYS = ("left", "I", "Enter", "Esc")


class Road(NamedTuple):
    """A way to the warp shop that is known without a recording."""
    way: tuple


# The cities since the update of 2026-12-30: a round place, on whose edge all shops stand, 412 m from the middle at
# (1100, 5100). The shops of 1052 stand as in 1051, only at other coordinates.
SHIFT = 20, 658, 70                     # from 1051 to 1052
TO_WARP = (1350, 374, 5100), (1445, 374, 5215)
WAYS = {1051: (Road(TO_WARP),), 1052: (Road(tuple(tuple(a + b for a, b in zip(p, SHIFT)) for p in TO_WARP)),)}
MOVED = 80.0            # metres from the end of a recorded trip to the warp shop: more, and the city was rebuilt since


def fits(trip, ways=WAYS):
    """False for a trip recorded before the city was rebuilt: its way leads nowhere now."""
    known = ways.get(trip.city)
    return not known or flat(trip.way[-1], known[-1].way[-1]) <= MOVED


def flat(a, b):
    """Distance on the map, without height."""
    return math.hypot(a[0] - b[0], a[2] - b[2])


class Trip:
    """One trip by hand: arrival actions, the way to the NPC, and what was done there.

    An action is (pause before it, name, x, y, place): x and y are shares of the game window. A click on
    the NPC itself also has place: two world places on the line of sight, at the ground and at head height, so that
    the NPC can be found again when the camera stands differently.
    """

    def __init__(self, city, window, way, arrival, npc, path=None):
        self.city, self.window, self.path = int(city), tuple(int(v) for v in window), path
        self.way = [tuple(map(float, p)) for p in way]
        self.arrival, self.npc = [self._action(a) for a in arrival], [self._action(a) for a in npc]
        if len(self.window) != 2 or not self.way or not self.npc \
                or not all(len(p) == 3 and all(map(math.isfinite, p)) for p in self.way):
            raise RouteError("This city trip is not usable.")

    @staticmethod
    def _action(a):
        pause, name, x, y, place = a
        if name not in KEYS or not all(map(math.isfinite, (pause, x, y))):
            raise RouteError("This city trip is not usable.")
        if place and len(place) != 6:
            raise RouteError("This city trip is not usable.")
        return float(pause), name, float(x), float(y), tuple(map(float, place)) if place else None


class TripStore:
    """One JSON file for each trip."""

    def __init__(self, folder):
        self.folder = Path(folder)

    def load(self):
        """(trips from old to new, names of files that could not be read)."""
        trips, bad = [], []
        for path in sorted(self.folder.glob("city-*.json"), key=lambda p: p.stem.rsplit("-", 1)[-1]):
            try:
                d = json.loads(path.read_text("utf-8"))
                trips.append(Trip(d["city"], d["window"], d["way"], d["arrival"], d["npc"], path))
            except (OSError, ValueError, KeyError, TypeError, RouteError):
                bad.append(path.name)
        return trips, bad

    def save(self, trip):
        self.folder.mkdir(parents=True, exist_ok=True)
        trip.path = self.folder / f"city-{trip.city}-{time.time_ns()}.json"
        temporary = trip.path.with_suffix(".tmp")
        temporary.write_text(json.dumps({"city": trip.city, "window": trip.window, "way": trip.way,
                                         "arrival": trip.arrival, "npc": trip.npc}), "utf-8")
        os.replace(temporary, trip.path)

    def delete(self, city):
        for path in self.folder.glob(f"city-{city}-*.json"):
            path.unlink()


class Streets:
    """All ways of one city, Trips or Roads, joined together, with the shortest way to the end of the last one."""

    def __init__(self, trips):
        self.points, self.next = [], {}
        edges, cells = defaultdict(list), defaultdict(list)
        for trip in trips:
            before = None
            for p in self._even(trip.way):
                i = len(self.points)
                self.points.append(p)
                if before is not None:
                    self._edge(edges, before, i)
                before = i
                cells[int(p[0] // JOIN), int(p[2] // JOIN)].append(i)
        self.goal = len(self.points) - 1
        for (cx, cz), here in cells.items():
            near = [j for dx in (-1, 0, 1) for dz in (-1, 0, 1) for j in cells.get((cx + dx, cz + dz), ())]
            for i in here:
                for j in near:
                    a, b = self.points[i], self.points[j]
                    if i < j and flat(a, b) <= JOIN and abs(a[1] - b[1]) <= LEVEL:
                        self._edge(edges, i, j)
        self.left = {self.goal: 0.0}                    # distance to the goal from each point
        queue = [(0.0, self.goal)]
        while queue:
            d, i = heapq.heappop(queue)
            if d > self.left[i]:
                continue
            for j, length in edges[i]:
                if d + length < self.left.get(j, math.inf):
                    self.left[j], self.next[j] = d + length, i
                    heapq.heappush(queue, (d + length, j))

    def _edge(self, edges, i, j):
        length = math.dist(self.points[i], self.points[j])
        edges[i].append((j, length))
        edges[j].append((i, length))

    @staticmethod
    def _even(way):
        yield way[0]
        for a, b in zip(way, way[1:]):
            n = max(1, math.ceil(math.dist(a, b) / SPACING))
            for k in range(1, n + 1):
                yield tuple(x + (y - x) * k / n for x, y in zip(a, b))

    def way_from(self, pos, avoid=()):
        """Points from the nearest street point to the goal, or None. Places near `avoid` are not used to join."""
        choice = [i for i in self.left if all(flat(self.points[i], a) > 40 for a in avoid)]
        if not choice:
            return None
        # A street above or below is far, however near it looks on the map.
        i = min(choice, key=lambda k: flat(self.points[k], pos) + 4 * max(0.0, abs(self.points[k][1] - pos[1]) - 5))
        out = [self.points[i]]
        while i != self.goal:
            i = self.next[i]
            out.append(self.points[i])
        return out
