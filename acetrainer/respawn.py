"""Coming back after a death: pressing Esc, and choosing the route to fly. No Windows code."""
from __future__ import annotations

import math

from acetrainer.flight import Stopped
from acetrainer.game import GameError

FALLEN = 3              # State.phase of a dead gear
FIRST = 8.0             # seconds from the death to the first Esc; worked live
AGAIN = 5.0             # seconds to the next try
TRIES = 4
SETTLE = 1.0            # seconds alive before flying, so the new position is in
LOST = 60.0             # seconds the ship may be missing from memory meanwhile
SAME_SPOT = 500.0       # routes ending this close to each other lead to the same spot
ON_IT = 300.0           # but no other one is taken when this near to the chosen one, whose spot may have been moved
KEY_ESC = 0x01


def is_dead(state):
    return state.hp <= 0 and state.phase == FALLEN


def pick_route(chosen, routes, state):
    """The nearest route to the chosen one's spot, or None if the chosen one is for another map."""
    if chosen is None or chosen.map != state.map:
        return None
    if chosen.project(state.pos)[0] <= ON_IT:
        return chosen
    same = [r for r in routes if r.map == chosen.map and math.dist(r.points[-1], chosen.points[-1]) <= SAME_SPOT]
    return min([chosen] + same, key=lambda r: r.project(state.pos)[0])


class Respawn:
    def __init__(self, now):
        self.next_press, self.seen_at = now + FIRST, now
        self.presses, self.alive_at, self.called = 0, None, False

    def missing(self, now):
        """The ship cannot be read. Raises Stopped when that lasts too long."""
        if now - self.seen_at > LOST:
            raise Stopped("The ship did not come back after the death.")

    def step(self, state, now, pad):
        """What to show, or None once the gear is alive and ready to fly. Raises Stopped."""
        self.seen_at = now
        if state.hp > 0:                # Esc would open a menu now
            if self.alive_at is None:
                self.alive_at = now
            return None if now - self.alive_at >= SETTLE else "Alive again."
        self.alive_at = None
        if now < self.next_press:
            return f"Pressing Esc in {self.next_press - now:.0f} s." if not self.presses else "Waiting for the respawn."
        if self.presses >= TRIES:
            raise Stopped(f"Esc was pressed {TRIES} times, but the gear did not respawn.")
        if not pad.in_front():
            if not self.called:
                self.called = True
                pad.beep()
            return "Click into the game, so it can respawn."
        self.presses += 1
        self.next_press = now + AGAIN
        try:
            pad.tap(KEY_ESC)
        except GameError:
            pass                        # the window went away just now; there is another try
        return "Waiting for the respawn."
