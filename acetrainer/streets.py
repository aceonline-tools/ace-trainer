"""The cities, the ways through them that the app knows, and the street map made from those."""
from __future__ import annotations

import heapq
import math
from collections import defaultdict
from typing import NamedTuple

from acetrainer.route import flat

CITIES = {1051: "BCU", 1052: "ANI"}      # map numbers and what players call them
SPACING = 5.0           # metres between street points
JOIN, LEVEL = 10.0, 10.0        # ways this close, and this close in height, are joined


class Road(NamedTuple):
    """A way through a city. The last one of a city ends at the warp shop."""
    way: tuple


# The cities since the update of 2026-12-30: a round place, on whose edge all shops stand, 412 m from the middle at
# (1100, 5100). The shops of 1052 stand as in 1051, only at other coordinates.
SHIFT = 20, 658, 70                     # from 1051 to 1052
TO_WARP = (1350, 374, 5100), (1445, 374, 5215)      # from where one arrives
TO_STORE = (1385, 374, 4955), (1415, 374, 4932), (1453, 374, 4924)      # beside the crowd in front of the warehouse, 20 m from a clerk
# All the way round, for a start from anywhere else: things stand in the middle, but nothing on this circle
AROUND = tuple((1100 + 320 * math.sin(math.radians(a)), 374, 5100 + 320 * math.cos(math.radians(a))) for a in range(0, 361, 10))


def _ways(*ways):
    return {city: tuple(Road(tuple(tuple(a + b for a, b in zip(p, shift)) for p in way)) for way in ways)
            for city, shift in ((1051, (0, 0, 0)), (1052, SHIFT))}


WAYS, STORE_WAYS = _ways(AROUND, TO_WARP), _ways(AROUND, TO_STORE)


class Streets:
    """All Roads of one city joined together, with the shortest way to the end of the last one."""

    def __init__(self, roads):
        self.points, self.next = [], {}
        edges, cells = defaultdict(list), defaultdict(list)
        for road in roads:
            before, self.start = None, len(self.points)     # where the last road begins
            for p in self._even(road.way):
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
