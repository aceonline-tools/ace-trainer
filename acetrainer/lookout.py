"""Turns the game's own city camera with the mouse, as a player does: wheel to stand further back, right drag to turn.

Nothing is written to the game. After every movement it looks at what the camera did, so it needs no fixed numbers for
how far a notch or a pixel goes. If the camera does not follow, it leaves it alone and the trip goes on without.
"""
from __future__ import annotations

import math

WIDE = 100.0            # metres from the character that are enough; near the furthest the game allows
NOTCHES = 25            # of the wheel, at most
EYES = 9.0              # the camera looks at this height of the character
FACING = 30.0           # degrees beside the wanted direction that are good enough for walking
DRAGS = 6               # for one turn, at most
FIRST, LONGEST = 40, 240        # pixels of the first drag, which shows how much a pixel turns, and of any


def wrap(degrees):
    return (degrees + 180) % 360 - 180


def heading(dx, dz):
    return math.degrees(math.atan2(dx, dz))


class Lookout:
    def __init__(self, note):
        self.note, self.due = note, 0.0
        self.far, self.sign, self.notches, self.idle, self.wide = None, 1, 0, 0, False
        self.gain, self.before, self.drags, self.stuck = None, None, 0, False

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

    def turn(self, off, view, pad, now, enough=FACING):
        """Turn the camera by this many degrees to the right. off: how much is still missing, given anew each time.

        True when it is near enough or cannot be turned.
        """
        if now < self.due:
            return False
        ahead = heading(view.m[2], view.m[10])
        if self.before:
            was, pixels = self.before
            turned, self.before = wrap(ahead - was), None
            if abs(turned) > 1:
                self.gain = turned / pixels
            elif self.gain is None:
                self.stuck = True
                self.note("the camera does not turn with the mouse")
        if self.stuck or abs(off) <= enough or self.drags >= DRAGS:
            self.drags = 0
            return True
        pixels = off / self.gain if self.gain else math.copysign(FIRST, off)
        pixels = round(max(-LONGEST, min(LONGEST, pixels))) or 1
        self.drags += 1
        pad.drag(pixels)
        self.before, self.due = (ahead, pixels), now + 0.6
        return False
