"""Decides where the cursor goes so that the ship turns towards a direction. No Windows code.

How the game steers (ao-4.6 ShuttleChild.cpp, checked on the live client on 2026-12-29): the cursor's distance
from the centre sets a turn rate. The ship builds up to it in about half a second, but drops to a lower rate on
the same side at once. A centred cursor stops the turn yet keeps the rate for later, so turning the other way
would first continue the old turn. Going just past the centre on the old side for one step removes that.
"""
from __future__ import annotations

import math
from typing import NamedTuple

FULL_TURN = (86.0, 60.0)    # degrees per second with the cursor at the edge: sideways, up and down
GAIN = 1.6                  # wanted degrees per second for each degree off
FURTHEST = 0.9              # share of the way to the window's edge; stays inside the window
NEAREST = 0.012             # the game ignores the cursor closer than 0.0075 to the centre
CLOSE_ENOUGH = 0.7          # degrees
BRAKE = 25.0                # degrees off at which it brakes, for a tighter turn
STEEP = 0.8                 # height share of a wanted direction (53 degrees) that needs a real dive or climb
WIDE = 60.0                 # degrees off at which it turns round level, instead of looping


class Command(NamedTuple):
    x: float                # share of the way from the centre to the right edge
    y: float                # and to the bottom edge
    brake: bool


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def unit(v):
    size = math.sqrt(dot(v, v))
    return tuple(x / size for x in v) if size > 1e-9 else None


def off_by(direction, up, wanted):
    """(sideways, upward) degrees to turn, as seen from the ship. Works when steep or upside down."""
    side, above, ahead = dot(wanted, cross(up, direction)), dot(wanted, up), dot(wanted, direction)
    across = math.hypot(side, above)
    angle = math.degrees(math.atan2(across, ahead))
    if across < 1e-6:                       # exactly ahead, or exactly behind: then any side will do
        return (angle, 0.0)
    return angle * side / across, angle * above / across


class Pilot:
    def __init__(self):
        self._kept = [0.0, 0.0]             # the turn the game may still remember, for each axis

    def steer(self, direction, up, wanted):
        side, above = off_by(direction, up, wanted)
        angle = math.hypot(side, above)
        if angle > WIDE:
            level = unit((wanted[0], 0.0, wanted[2]))
            if level and abs(wanted[1]) < STEEP:
                side, above = off_by(direction, up, level)
        return Command(self._share(0, side), -self._share(1, above), angle > BRAKE)

    def _share(self, axis, off):
        if abs(off) < CLOSE_ENOUGH:
            return 0.0
        share = max(-FURTHEST, min(FURTHEST, GAIN * off / FULL_TURN[axis]))
        share = math.copysign(max(abs(share), NEAREST), share)
        kept = self._kept[axis]
        if kept * share < 0 and abs(kept) > NEAREST:
            share = math.copysign(NEAREST, kept)
        self._kept[axis] = share
        return share
