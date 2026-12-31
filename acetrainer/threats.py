"""Missiles that fly at the player, from the game's own list of everything that was fired. Read-only.

The scene object has a pointer to a plain CWeapon; every shot in the air hangs below it as a linked list. A shot says
who fired it, at whom, where it is and where its nose points. Places as in ao-4.6 (Weapon.h, AtumNode.h), confirmed on
the live client on 2026-12-29.
"""
from __future__ import annotations

import math
import struct
from collections import deque
from typing import NamedTuple, Optional

from acetrainer.game import POS as BODY_POS, GameError, _is_address, _pointer, is_a, slot
from acetrainer.pilot import dot, off_by, unit

SCENE_NAME, SCENE_SLOT = b".?AVCSceneData@@\0", 0x11045E8
LIST_NAME = b".?AVCWeapon@@\0"
MISSILES = (b".?AVCWeaponMissileData@@\0", b".?AVCWeaponRocketData@@\0")
ATTACKERS = (b".?AVCMonsterData@@\0", b".?AVCEnemyData@@\0")
NEXT, CHILD, ATTACKER, TARGET, POS, NOSE = 16, 24, 48, 56, 64, 112
ENTRY = 128
MOST = 300              # shots looked at in one reading
SCENE = 2048            # bytes of the scene searched for the list
HIT_AT = 30.0           # metres from the ship's centre
WINDOW = 0.2            # seconds over which speeds are measured
AT_YOU = 0.94           # cosine of 20 degrees: with its nose this close to the ship it is coming
LATEST = 10.0           # seconds; further ahead says nothing, because missiles turn


class Missile(NamedTuple):
    away: float                 # metres
    where: str                  # "behind left"
    seconds: Optional[float]    # until it hits, or None if it is not heading for the ship now
    by: int = 0                 # who fired it, or the missile itself if that is not known (any more)
    at: tuple = (0.0, 0.0, 0.0)     # where that is
    known: bool = False         # by is the attacker


def where(side, above):
    """In words, from degrees to the right and up as seen from the ship."""
    angle = math.hypot(side, above)
    out = ["ahead" if angle < 60 else "behind" if angle > 120 else ""]
    if 15 < angle < 165:
        out += ["right" if side > 0 else "left"] if abs(side) > angle * 0.4 else []
        out += ["above" if above > 0 else "below"] if abs(above) > angle * 0.4 else []
    return " ".join(w for w in out if w)


class _Speed:
    """Metres per second of something, from its last places."""

    def __init__(self):
        self.places = deque()

    def add(self, now, pos):
        self.places.append((now, pos))
        while len(self.places) > 2 and now - self.places[1][0] >= WINDOW:
            self.places.popleft()
        began, first = self.places[0]
        return math.dist(pos, first) / (now - began) if now - began >= WINDOW / 2 else None


def time_to_hit(away, ahead, own, speed):
    """Seconds until a missile that keeps its nose on the ship is there, or None if it never catches it.

    ahead: how much of the ship's movement is straight away from the missile, 1 to -1. The formula for a chase.
    """
    if speed > own * 1.02:
        return max(0.0, away - HIT_AT) * (speed + own * ahead) / (speed * speed - own * own)
    closing = speed - own * ahead
    return max(0.0, away - HIT_AT) / closing if closing > 0.1 * speed else None


class Threats:
    """The missiles aimed at the ship at this address."""

    def __init__(self, mem, ship):
        self.mem, self.ship, self._known = mem, ship, {}
        self._base, self._size = mem.module()
        self._own, self._speeds = _Speed(), {}
        self.scene = _pointer(mem, slot(mem, SCENE_SLOT, SCENE_NAME))
        if not self._is(self.scene, SCENE_NAME):
            raise GameError("The game's scene is not at its known place.")
        for i, p in enumerate(struct.unpack(f"<{SCENE // 8}Q", mem.read(self.scene, SCENE))):
            if self._is(p, LIST_NAME):
                self.list_at = self.scene + 8 * i
                return
        raise GameError("The game's list of shots was not found.")

    def _is(self, address, *names):
        """Is this an object of one of these classes? Remembered for each class, so it is quick."""
        if not _is_address(address):
            return False
        key = _pointer(self.mem, address), names
        if key not in self._known:
            self._known[key] = any(is_a(self.mem, self._base, self._size, address, name) for name in names)
        return self._known[key]

    def _aimed(self):
        """(address, position, nose, attacker) of each missile aimed at the ship."""
        top = _pointer(self.mem, self.list_at)
        if not self._is(top, LIST_NAME):
            raise GameError("The game's list of shots is gone.")
        at, seen = _pointer(self.mem, top + CHILD), set()
        while _is_address(at) and at not in seen and len(seen) < MOST:
            seen.add(at)
            blob = self.mem.read(at, ENTRY)
            if struct.unpack_from("<Q", blob, TARGET)[0] == self.ship and self._is(at, *MISSILES):
                pos, nose = struct.unpack_from("<3f", blob, POS), struct.unpack_from("<3f", blob, NOSE)
                if all(math.isfinite(v) and abs(v) < 1e5 for v in (*pos, *nose)):
                    yield at, pos, nose, struct.unpack_from("<Q", blob, ATTACKER)[0]
            at = struct.unpack_from("<Q", blob, NEXT)[0]

    def _place(self, attacker):
        """Where a monster or another player is, or None if it is gone."""
        if not self._is(attacker, *ATTACKERS):
            return None
        pos = struct.unpack("<3f", self.mem.read(attacker + BODY_POS, 12))
        return pos if all(math.isfinite(v) and abs(v) < 1e5 for v in pos) else None

    def read(self, state, now):
        """The missiles now, the most urgent first."""
        own, out, speeds, places = self._own.add(now, state.pos), [], {}, {}
        for at, pos, nose, attacker in self._aimed():
            speeds[at] = track = self._speeds.get(at) or _Speed()
            if track.places and math.dist(track.places[-1][1], pos) > 300:
                track.places.clear()                # another missile at the same place in memory
            speed = track.add(now, pos)
            gap = [a - b for a, b in zip(pos, state.pos)]
            line, away = unit(gap) or state.dir, math.hypot(*gap)
            seconds = None
            if speed and own is not None and -dot(unit(nose) or line, line) > AT_YOU:
                left = time_to_hit(away, -dot(state.dir, line), own, speed)
                seconds = left if left is not None and left <= LATEST else None
            if attacker not in places:
                places[attacker] = self._place(attacker)
            by = (attacker, places[attacker], True) if places[attacker] else (at, pos, False)
            out.append(Missile(away, where(*off_by(state.dir, state.up, line)), seconds, *by))
        self._speeds = speeds
        return tuple(sorted(out, key=lambda m: (m.seconds is None, m.away if m.seconds is None else m.seconds)))
