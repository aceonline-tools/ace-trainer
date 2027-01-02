"""Recorded routes: collecting points, saving them, and finding the way along them."""
from __future__ import annotations

import json
import math
import os
import time
from bisect import bisect_right
from pathlib import Path

from acetrainer.state import NATIONS

SPACING = 100.0         # metres between saved points (1 in the game's world is 1 m on its screen)
SHORTEST = 500.0        # a route shorter than this is a mistake
EDGE = 120.0            # closer than this to the map edge the game takes over the mouse
JUMP = 1000.0           # moving further than this between two readings is a warp
AT_SPOT = 300.0         # a recording begun this near to the spot of the chosen route goes on from there
LANDING, ASIDE = 300.0, 50.0    # a new end leaves the old route at most this much before the nearest place, as the old one may
#                                 go down to the ground there, and only while that is hardly further away on the map


class RouteError(Exception):
    """The message is shown to the user."""


def flat(a, b):
    """Distance on the map, without height."""
    return math.hypot(a[0] - b[0], a[2] - b[2])


def distance_to_segment(p, a, b):
    """(distance, share of the way from a to b) of the point on a-b closest to p."""
    ab = [y - x for x, y in zip(a, b)]
    length = sum(v * v for v in ab)
    t = 0.0 if not length else max(0.0, min(1.0, sum((q - x) * v for q, x, v in zip(p, a, ab)) / length))
    return math.dist(p, [x + t * v for x, v in zip(a, ab)]), t


class Route:
    def __init__(self, name, map_id, points, path=None, exact=False, nation=""):
        """exact: fly right up to the last point, which is in the air. Else it may be on the ground, where the player landed.
        nation: whose characters it is for; "": not known, so for all."""
        self.name, self.map, self.path, self.exact, self.nation = name, map_id, path, exact, nation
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

    def before(self, pos):
        """The points up to where the way to this place leaves the route."""
        way = leave = self.project(pos)[1]
        most = flat(self.at(way), pos) + ASIDE
        while leave > max(0.0, way - LANDING) and flat(self.at(leave - 10), pos) <= most:
            leave -= 10
        return [p for p, at in zip(self.points, self.ways) if at < leave - 1] + [self.at(leave)]

    def ending_at(self, pos, name):
        """A new route that leaves this one near a place and goes straight there."""
        new = self.before(pos) + [pos]
        if sum(map(math.dist, new, new[1:])) < SHORTEST:
            raise RouteError("That is too near to the start of the route, so nothing was saved.")
        return Route(name, self.map, new, exact=True, nation=self.nation)

    def suits(self, nation):
        """Whether a character of this nation can use it. The two start at different places, and mostly on different maps."""
        return not nation or not self.nation or nation == self.nation

    def last(self):
        """Length of the last straight piece."""
        return math.dist(*self.points[-2:])


def continues(route, state):
    """Whether a recording begun here makes this route longer: the ship is at its spot, not at its start."""
    return (route is not None and route.map == state.map and flat(route.points[-1], state.pos) <= AT_SPOT
            and math.dist(route.points[-1], state.pos) < math.dist(route.points[0], state.pos))


class Recorder:
    """Collects points while the player flies. after: the route that this makes longer, if any."""

    def __init__(self, after=None):
        self.map, self.points, self.last, self.length, self.after = None, [], None, 0.0, after
        self.nation = after.nation if after else ""

    def add(self, state):
        if state.hp <= 0:
            raise RouteError("The gear died, so the recording was thrown away.")
        if self.map is None:
            self.map, self.nation = state.map, state.nation or self.nation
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
        if self.after and self.length >= SPACING:           # its first point may be on the ground
            return Route(name, self.map, self.after.before(self.points[0]) + self.points[1:], nation=self.nation)
        if self.after:
            raise RouteError("Too short, so nothing was saved. Fly from the old spot to the new one.")
        if self.length < SHORTEST:
            raise RouteError("Too short, so nothing was saved. Start at the respawn place and fly to your spot.")
        return Route(name, self.map, self.points, nation=self.nation)


class Store:
    """One JSON file for each route."""

    def __init__(self, folder):
        self.folder = Path(folder)

    def load(self):
        """(routes sorted by name, names of files that could not be read)."""
        routes, bad = [], []
        for path in sorted(self.folder.glob("route-*.json")):
            try:
                routes.append(self.read(path))
                routes[-1].path = path
            except (OSError, RouteError):
                bad.append(path.name)
        return sorted(routes, key=lambda r: r.name.lower()), bad

    def read(self, path):
        """The Route in a file, which can be from somebody else. It belongs to no file here yet."""
        try:
            data = json.loads(Path(path).read_text("utf-8"))
            nation = data.get("nation", "BCU")              # before 0.23 the app was for BCU only
            return Route(str(data["name"])[:80], int(data["map"]), data["points"], exact=data.get("exact") is True,
                         nation=nation if nation in NATIONS.values() else "")
        except (ValueError, KeyError, TypeError, OverflowError, RecursionError, AttributeError, RouteError):
            raise RouteError("That file is not a route.") from None

    def save(self, route):
        self.folder.mkdir(parents=True, exist_ok=True)
        if route.path is None:
            route.path = self.folder / f"route-{time.time_ns()}.json"
        self.write(route, route.path)

    def write(self, route, path):
        points = [[round(v, 1) for v in p] for p in route.points]
        temporary = Path(path).with_suffix(".tmp")      # so a crash cannot leave half a file
        temporary.write_text(json.dumps({"name": route.name, "map": route.map, "points": points,
                                         "exact": route.exact, "nation": route.nation}, ensure_ascii=False), "utf-8")
        os.replace(temporary, path)

    def delete(self, route):
        if route.path:
            route.path.unlink(missing_ok=True)
