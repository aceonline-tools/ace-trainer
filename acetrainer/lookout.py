"""Turns the game's own city camera with the mouse, as a player does: wheel to stand further back, right drag to
turn it and to look down from above.

Nothing is written to the game. After every movement it looks at what the camera did, so it needs no fixed numbers for
how far a notch or a pixel goes. If the camera does not follow, it leaves it alone and the trip goes on without.
"""
from __future__ import annotations

import math

WIDE = 100.0            # metres from the character that are enough; near the furthest the game allows
NOTCHES = 25            # of the wheel, at most
EYES = 9.0              # the camera looks at this height of the character
FACING = 30.0           # degrees beside the wanted direction that are good enough for walking
STEEP, PLAIN = 80.0, 35.0       # degrees down for walking: from above, where little hides the ground, or as on arrival
SLACK = 6.0             # degrees beside these that are good enough
DRAGS = 9               # for one turn, at most
STARTS = (0.0, 0.0), (0.24, -0.3), (-0.4, 0.1), (0.0, -0.4), (0.44, 0.24)      # where a drag begins, as for Pad.cursor: one that
#                         begins on a player does nothing, so the next place is tried
FIRST, LONGEST, TALLEST = 40, 240, 150          # pixels: the first drag, which shows how much a pixel turns, and the
#                                                 longest sideways and up or down


def wrap(degrees):
    return (degrees + 180) % 360 - 180


def heading(dx, dz):
    return math.degrees(math.atan2(dx, dz))


def down(view):
    """Degrees by which the camera looks down."""
    return math.degrees(math.asin(max(-1.0, min(1.0, -view.m[6]))))


class _Drag:
    """Turning the camera one way by dragging, with a look after each drag at what it did."""

    def __init__(self, send, longest):
        self.send, self.longest = send, longest         # send(pad, pixels, start)
        self.gain, self.before, self.drags, self.first, self.stuck = None, None, 0, 1, False
        self.start = self.idle = 0                      # which of STARTS; drags in a row that did nothing

    def turn(self, off, angle, pad, enough):
        """True when it is near enough, or cannot be turned any further."""
        ended = False
        if self.before:
            was, pixels = self.before
            turned, self.before = wrap(angle - was), None
            self.idle = 0 if abs(turned) > 1 else self.idle + 1
            if not self.idle:
                self.gain = turned / pixels
            else:
                self.start += 1
                if self.gain:
                    ended = abs(self.gain * pixels) > 5 and self.idle >= 3      # the game does not let it turn further
                else:
                    self.stuck = self.idle > len(STARTS)
                    self.first = -self.first            # perhaps it is at its end on that side
        if self.stuck or ended or abs(off) <= enough or self.drags >= DRAGS:
            self.drags = self.idle = 0
            return True
        pixels = off / self.gain if self.gain else math.copysign(FIRST, off) * self.first
        pixels = round(max(-self.longest, min(self.longest, pixels))) or 1
        self.drags += 1
        self.send(pad, pixels, STARTS[self.start % len(STARTS)])
        self.before = angle, pixels
        return False


class Lookout:
    def __init__(self, note):
        self.note, self.due = note, 0.0
        self.far, self.sign, self.notches, self.idle, self.wide = None, 1, 0, 0, False
        self.across = _Drag(lambda pad, pixels, start: pad.drag(pixels, 0, start), LONGEST)
        self.upright = _Drag(lambda pad, pixels, start: pad.drag(0, pixels, start), TALLEST)
        self.wanted, self.ready = STEEP, False          # ready: it looks down as wanted for walking

    def step_back(self, pos, view, pad, now):
        """Wheel out. True when it is far enough, or gets no further."""
        if self.wide or now < self.due:
            return self.wide
        far = math.dist(view.eye(), (pos[0], pos[1] + EYES, pos[2]))
        if self.far is None:
            self.start = far
        elif far < self.far - 0.5 and self.notches == 1:
            self.sign = -1                      # this wheel goes the other way round
        elif far < self.far + 0.5:
            self.idle += 1
        else:
            self.idle = 0
        self.far = far
        if far >= WIDE or self.idle >= 3 or self.notches >= NOTCHES:
            self.wide = True
            self.note(f"camera {self.start:.0f} m away, now {far:.0f} m after {self.notches} notches of the wheel")
            return True
        pad.cursor(0, 0)
        pad.wheel(self.sign)
        self.notches += 1
        self.due = now + 0.15
        return False

    def turn(self, off, view, pad, now):
        """Turn the camera by this many degrees to the right. off: how much is still missing, given anew each time.

        True when it is near enough or cannot be turned.
        """
        return self._drag(self.across, "sideways", off, heading(view.m[2], view.m[10]), pad, now, FACING)

    def tilt(self, off, view, pad, now):
        """The same, by this many degrees further down."""
        self.ready = False
        return self._drag(self.upright, "up and down", off, down(view), pad, now, SLACK)

    def _drag(self, way, name, off, angle, pad, now, enough):
        if now < self.due:
            return False
        known = way.stuck
        if way.turn(off, angle, pad, enough):
            if way.stuck and not known:
                self.note(f"the camera does not turn {name} with the mouse")
            return True
        self.due = now + 0.6
        return False

    def rise(self, view, pad, now):
        """Look down on the character for walking. True when it does, or cannot."""
        if not self.ready and self.tilt(self.wanted - down(view), view, pad, now):
            self.ready = True
            self.note(f"the camera looks down by {down(view):.0f} degrees")
        return self.ready

    def walk(self):
        """Something else turned the camera; the next rise() sets it for walking again."""
        self.wanted, self.ready = STEEP, False

    def other(self):
        """Walking did not work with this view, so use the other one: from above, or as on arrival."""
        self.wanted, self.ready = PLAIN if self.wanted == STEEP else STEEP, False
