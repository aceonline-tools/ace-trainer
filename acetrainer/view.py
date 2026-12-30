"""The game's camera as numbers: where a place in the world is on the screen, and the other way round."""
from __future__ import annotations

import math

RING, AHEAD = 17.5, 42      # the game's warning arrows: on a ring this wide, this far ahead of its camera


class View:
    """view: 16 floats, row by row (Direct3D). scale_x, scale_y: the projection's two scales.
    back: how far the picture is slid back behind the game's camera (zoom.py), normally 0.

    Screen places are shares of the game window: 0,0 top left, 1,1 bottom right.
    """

    def __init__(self, view, scale_x, scale_y, back=0.0):
        self.m, self.sx, self.sy, self.back = view, scale_x, scale_y, back

    def _to_camera(self, p):
        """Right, up and ahead, seen from where the picture is taken."""
        m = self.m
        x, y, z = (p[0] * m[i] + p[1] * m[4 + i] + p[2] * m[8 + i] + m[12 + i] for i in range(3))
        return x, y, z + self.back

    def usable(self):
        m = self.m
        if not all(map(math.isfinite, (*m, self.sx, self.sy, self.back))) or self.back < 0:
            return False
        if not all(0.001 < abs(s) < 1000 for s in (self.sx, self.sy)):      # below 0: upside down, FOV above 180
            return False
        rows = [m[0:3], m[4:7], m[8:11]]                # a pure turn: rows of length 1, at right angles
        return all(abs(sum(a * b for a, b in zip(rows[i], rows[j])) - (i == j)) < 0.01
                   for i in range(3) for j in range(i, 3))

    def eye(self):
        """Where the picture is taken from."""
        m = self.m
        return tuple(-sum(m[4 * i + j] * m[12 + j] for j in range(3)) - self.back * m[4 * i + 2] for i in range(3))

    def project(self, p):
        """Screen place of a world place, or None if it is behind the camera."""
        x, y, z = self._to_camera(p)
        if z < 1:
            return None
        return (1 + x / z * self.sx) / 2, (1 - y / z * self.sy) / 2

    def arrow(self, p):
        """Where the game marks an attacker at this place: (x, y, direction on the screen or None).

        Inside the picture that is the attacker itself, without a direction. Otherwise it is the game's arrow, on a
        ring around the middle (INFTarget.cpp, RenderOutSideMonster). None if it is exactly behind.
        """
        at = self.project(p)
        if at and 0 < at[0] < 1 and 0 < at[1] < 1:
            return *at, None
        x, y, _ = self._to_camera(p)
        n = math.hypot(x, y)
        if n < 1e-3:
            return None
        x, y = x / n, y / n
        slope = RING / (AHEAD + self.back)
        flip = math.copysign(1, self.sy)
        return (1 + slope * x * self.sx) / 2, (1 - slope * y * self.sy) / 2, (x * flip, -y * flip)

    def ray(self, x, y):
        """Direction from the eye through a screen place, length 1."""
        c, m = ((2 * x - 1) / self.sx, (1 - 2 * y) / self.sy, 1.0), self.m
        d = [sum(m[4 * i + j] * c[j] for j in range(3)) for i in range(3)]
        n = math.sqrt(sum(v * v for v in d))
        return tuple(v / n for v in d)

    def on_ground(self, x, y, height):
        """World place under a screen place on level ground at this height, or None above the horizon."""
        e, d = self.eye(), self.ray(x, y)
        if d[1] > -0.02 or e[1] <= height:
            return None
        t = (height - e[1]) / d[1]
        return tuple(a + t * b for a, b in zip(e, d))
