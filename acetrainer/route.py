"""Recorded routes: collecting points, saving them, and finding the way along them."""
from __future__ import annotations

import json
import math
import os
import time
from bisect import bisect_right
from pathlib import Path

SPACING = 100.0         # metres between saved points (1 in the game's world is 1 m on its screen)
SHORTEST = 500.0        # a route shorter than this is a mistake
EDGE = 120.0            # closer than this to the map edge the game takes over the mouse
JUMP = 1000.0           # moving further than this between two readings is a warp


class RouteError(Exception):
    """The message is shown to the user."""


def distance_to_segment(p, a, b):
    """(distance, share of the way from a to b) of the point on a-b closest to p."""
    ab = [y - x for x, y in zip(a, b)]
    length = sum(v * v for v in ab)
    t = 0.0 if not length else max(0.0, min(1.0, sum((q - x) * v for q, x, v in zip(p, a, ab)) / length))
    return math.dist(p, [x + t * v for x, v in zip(a, ab)]), t


class Route:
    def __init__(self, name, map_id, points, path=None):
        self.name, self.map, self.path = name, map_id, path
        self.points = [tuple(map(float, p)) for p in points]
        if len(self.points) < 2 or not all(len(p) == 3 and all(map(math.isfinite, p)) for p in self.points):
            raise RouteError("This route has no usable points.")
        self.ways = [0.0]       # distance along the route at each point
        for a, b in zip(self.points, self.points[1:]):
            self.ways.append(self.ways[-1] + math.dist(a, b))
        self.length = self.ways[-1]

    def at(self, way):
        """The point this far along the route."""
        way = max(0.0, min(self.length, way))
        i = min(bisect_right(self.ways, way), len(self.points) - 1)
        a, b, start, end = self.points[i - 1], self.points[i], self.ways[i - 1], self.ways[i]
        t = (way - start) / (end - start) if end > start else 0.0
        return tuple(x + t * (y - x) for x, y in zip(a, b))

    def project(self, pos, since=0.0, until=math.inf):
        """(distance to the route, how far along) for the closest place between since and until."""
        best = (math.inf, since)
        for i in range(len(self.points) - 1):
            start, end = self.ways[i], self.ways[i + 1]
            if end < since or start > until:
                continue
            away, t = distance_to_segment(pos, self.points[i], self.points[i + 1])
            best = min(best, (away, max(since, start + t * (end - start))))
        return best


class Recorder:
    """Collects points while the player flies."""

    def __init__(self):
        self.map, self.points, self.last, self.length = None, [], None, 0.0

    def add(self, state):
        if state.hp <= 0:
            raise RouteError("The gear died, so the recording was thrown away.")
        if self.map is None:
            self.map = state.map
        if state.map != self.map or (self.last and math.dist(state.pos, self.last) > JUMP):
            raise RouteError("You changed map or warped, so the recording was thrown away.")
        if min(state.pos[0], state.pos[2]) < EDGE:
            raise RouteError("That touched the map edge, so the recording was thrown away. "
                             "The game turns the ship by itself there.")
        self.last = state.pos
        if not self.points or math.dist(state.pos, self.points[-1]) >= SPACING:
            self._append(state.pos)

    def _append(self, pos):
        if self.points:
            self.length += math.dist(pos, self.points[-1])
        self.points.append(pos)

    def finish(self, name):
        if self.last and self.last != self.points[-1]:
            self._append(self.last)
        if self.length < SHORTEST:
            raise RouteError("Too short, so nothing was saved. Start at the respawn place and fly to your spot.")
        return Route(name, self.map, self.points)


class Store:
    """One JSON file for each route."""

    def __init__(self, folder):
        self.folder = Path(folder)

    def load(self):
        """(routes sorted by name, names of files that could not be read)."""
        routes, bad = [], []
        for path in sorted(self.folder.glob("route-*.json")):
            try:
                data = json.loads(path.read_text("utf-8"))
                routes.append(Route(str(data["name"]), int(data["map"]), data["points"], path))
            except (OSError, ValueError, KeyError, TypeError, RouteError):
                bad.append(path.name)
        return sorted(routes, key=lambda r: r.name.lower()), bad

    def save(self, route):
        self.folder.mkdir(parents=True, exist_ok=True)
        if route.path is None:
            route.path = self.folder / f"route-{time.time_ns()}.json"
        points = [[round(v, 1) for v in p] for p in route.points]
        temporary = route.path.with_suffix(".tmp")      # so a crash cannot leave half a file
        temporary.write_text(json.dumps({"name": route.name, "map": route.map, "points": points},
                                        ensure_ascii=False), "utf-8")
        os.replace(temporary, route.path)

    def delete(self, route):
        if route.path:
            route.path.unlink(missing_ok=True)
