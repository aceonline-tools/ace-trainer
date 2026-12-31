"""One flight along a route, a step at a time. No Windows code; the pad does the pressing."""
from __future__ import annotations

import math

from acetrainer.pilot import Command, Pilot, unit

AHEAD = 350.0           # aim at the point this far along the route
SLIDE = 1000.0          # at most this much further ahead when it is off the route
ARRIVED = 200.0
EXACT, PASSES = 60.0, 8.0       # a route with an exact end: this near to it, or this many seconds after ARRIVED
SEARCH = 600.0          # how far ahead progress may move in one step, so crossings do not confuse it
BLOCKED = (3.0, 100.0)  # seconds, metres: moving less than this means a wall or a stopped ship
NO_PROGRESS = 12.0      # seconds without getting further along
GRACE = 1.0             # seconds after arriving before a moved mouse means the player takes over
CIRCLE = 0.7            # cursor position while waiting at the spot
KEY_W, KEY_S = 0x11, 0x1F


class Stopped(Exception):
    """The flight is over and everything has been released. The message is shown to the user."""

    def __init__(self, reason, arrived=False):
        super().__init__(reason)
        self.arrived = arrived


def circle(pilot, state, down=0.0):
    """The Command that keeps a ship in a small level circle, or takes it down in one. down: metres for each one ahead."""
    level = unit((state.dir[0], -down * math.hypot(state.dir[0], state.dir[2]), state.dir[2])) or state.dir
    return Command(CIRCLE, pilot.steer(state.dir, state.up, level).y, True)


class Flight:
    def __init__(self, route, pad):
        self.route, self.pad, self.pilot = route, pad, Pilot()
        self.way = self.off = 0.0
        self.began = self.arrived_at = None
        self.circling, self.near_at = False, None
        self.trace = []         # what happened, for the report

    def step(self, state, now):
        """Do one step. Raises Stopped, with everything released, when the flight is over."""
        try:
            self._checks(state, now)
            if self.began is None:
                self._begin(state, now)
            if not self.circling:
                self._progress(state, now)
            command = circle(self.pilot, state) if self.circling else self._follow(state)
            self.pad.cursor(command.x, command.y)
            self.pad.hold(KEY_S, command.brake)
            if not self.circling:
                self.trace.append((round(now - self.began, 2), *(round(v) for v in state.pos),
                                   *(round(v, 2) for v in state.dir), round(command.x, 3), round(command.y, 3),
                                   int(command.brake), round(self.way), round(self.off)))
        except Stopped as e:
            self.let_go(centre=not e.arrived)
            raise
        except BaseException:
            self.pad.release()
            raise

    def let_go(self, centre=True):
        self.pad.release()
        if centre and self.pad.in_front():
            self.pad.cursor(0, 0)       # otherwise the ship would go on turning

    def _checks(self, state, now):
        if state.hp <= 0:
            raise Stopped("The gear died on the way.")
        if state.map != self.route.map:
            raise Stopped(f"This route is for map {self.route.map}, but you are on map {state.map}.")
        # On the way a moved mouse changes nothing: the next step puts it back. At the spot it means "my turn".
        in_front = self.pad.in_front()
        if self.circling and (not in_front or (now - self.arrived_at > GRACE and self.pad.cursor_moved())):
            raise Stopped("Back at your spot. You have control.", arrived=True)
        if not in_front:
            raise Stopped("The game window is not in front any more.")

    def _begin(self, state, now):
        self.off, self.way = self.route.project(state.pos)
        self.began = self.best_at = self.moved_at = now
        self.best, self.closest, self.moved_from = self.way, self.off, state.pos
        self.pad.tap(KEY_W)                             # a stopped ship ignores the mouse

    def _progress(self, state, now):
        self.off, self.way = self.route.project(state.pos, self.way, self.way + SEARCH)
        if self.way > self.best + 20 or self.off < self.closest - 20:
            self.best, self.closest, self.best_at = max(self.best, self.way), min(self.closest, self.off), now
        if now - self.best_at > NO_PROGRESS:
            raise Stopped("Not getting any further along the route.")
        if math.dist(state.pos, self.moved_from) > BLOCKED[1]:
            self.moved_from, self.moved_at = state.pos, now
        elif now - self.moved_at > BLOCKED[0]:
            raise Stopped("The ship is not moving. It may be against a wall.")
        away = math.dist(state.pos, self.route.points[-1])
        if self.near_at is None and away < ARRIVED and self.way > self.route.length - 2 * ARRIVED:
            self.near_at = now
        if self.near_at is not None and (not self.route.exact or away < EXACT or now - self.near_at > PASSES):
            self.circling, self.arrived_at = True, now
            self.pad.beep()

    def _follow(self, state):
        # Further off means aiming further ahead, so it slides back in instead of diving straight at the route.
        target = self.route.at(self.way + AHEAD + max(0.0, min(SLIDE, self.off - 100)))
        wanted = unit([t - p for t, p in zip(target, state.pos)]) or state.dir
        return self.pilot.steer(state.dir, state.up, wanted)
