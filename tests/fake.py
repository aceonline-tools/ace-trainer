"""A stand-in for the game and the mouse and keyboard. It turns and flies with the rates measured live."""
import math

from acetrainer.flight import KEY_S, KEY_W
from acetrainer.pilot import cross, dot, unit
from acetrainer.respawn import KEY_ESC
from acetrainer.state import State

FRAME = 1 / 60


def turn(v, axis, degrees):
    a = math.radians(degrees)
    c, s, k = math.cos(a), math.sin(a), dot(axis, v) * (1 - math.cos(a))
    return tuple(x * c + y * s + z * k for x, y, z in zip(v, cross(axis, v), axis))


class FakeGame:
    def __init__(self, pos=(9830.0, 650.0, 5720.0), direction=(-1, 0, 0), up=(0, 1, 0), agility=1.0, map_id=3003,
                 cruise=288.0):
        self.nation = "BCU"
        self.t, self.pos, self.dir, self.up = 0.0, tuple(pos), unit(direction), unit(up)
        self.hp, self.map, self.agility = 900.0, map_id, agility
        self.cruise = self.speed = cruise       # depends on the engine
        self.rate = [0.0, 0.0]
        self.wall_x = None                      # the ship cannot get below this x
        self.stopped = False                    # like "ship stopped" in the game
        self.home, self.home_map, self.esc_needed = (9830.0, 650.0, 5720.0), map_id, 1     # respawning
        self.at = self.placed = (0.0, 0.0)
        self.can_bring = False                  # Windows may refuse to put the game in front
        self.buttons = set()                    # mouse buttons that are down
        self.front, self.down, self.beeps, self.pressed, self.wanted_keys = True, set(), 0, [], []

    # what the ship shows
    def state(self):
        return State(self.pos, self.dir, self.up, self.hp, 900, self.map, 0 if self.hp > 0 else 3, 1200.0, self.nation)

    def run(self, seconds):
        for _ in range(max(1, round(seconds / FRAME))):
            self._frame()
        self.t += seconds

    def _frame(self):
        if self.hp <= 0 or self.stopped:
            return
        side = cross(self.up, self.dir)
        for axis, (share, full) in enumerate(((self.at[0], 86.0), (-self.at[1], 60.0))):
            if abs(share) <= 0.0075:
                continue                        # no turning, but the rate is kept
            goal = share * full * self.agility
            rate = self.rate[axis] + 2.0 * goal * FRAME
            self.rate[axis] = min(rate, goal) if goal > 0 else max(rate, goal)
            step = self.rate[axis] * FRAME
            if axis == 0:
                self.dir = turn(self.dir, self.up, step)
            else:
                self.dir, self.up = turn(self.dir, side, -step), turn(self.up, side, -step)
        level = [a - b * self.dir[1] for a, b in zip((0, 1, 0), self.dir)]     # the ship rolls upright slowly
        self.dir = unit(self.dir)
        lean = [u + 0.02 * v for u, v in zip(self.up, level)]
        self.up = unit([u - dot(lean, self.dir) * d for u, d in zip(lean, self.dir)])
        goal = self.cruise * (0.53 if KEY_S in self.down else 1.0)
        self.speed += (goal - self.speed) * FRAME * 2
        self.pos = tuple(p + d * self.speed * FRAME for p, d in zip(self.pos, self.dir))
        if self.wall_x is not None and self.pos[0] < self.wall_x:
            self.pos = (self.wall_x, *self.pos[1:])

    # what the pad does
    def in_front(self):
        return self.front

    def bring(self):
        self.front = self.front or self.can_bring

    def area(self):
        return (100, 50, 1008, 729) if self.front else None

    def cursor(self, x, y):
        self.at = self.placed = (x, y)

    def cursor_moved(self):
        return self.at != self.placed

    def hold(self, key, on):
        (self.down.add if on else self.down.discard)(key)

    def button(self, name, on):
        (self.buttons.add if on else self.buttons.discard)(name)

    def tap(self, key):
        self.pressed.append(key)
        if key == KEY_W:
            self.stopped = False
        if key == KEY_ESC and self.hp <= 0:
            self.esc_needed -= 1
            if self.esc_needed <= 0:
                self.hp, self.pos, self.map, self.rate = 900.0, self.home, self.home_map, [0.0, 0.0]
                self.dir, self.up = (-1.0, 0.0, 0.0), (0.0, 1.0, 0.0)

    def release(self):
        self.down.clear()
        self.buttons.clear()

    def beep(self):
        self.beeps += 1

    def hotkeys(self):
        keys, self.wanted_keys = self.wanted_keys, []
        return set(keys)
