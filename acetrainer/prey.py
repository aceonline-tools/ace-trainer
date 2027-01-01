"""Which mob to shoot, while the gear stands on the ground with the siege skill on.

The game itself locks on to the nearest mob in the front half of the view that is close to the cursor on the screen, and
the gear turns towards it. It keeps that mob until it is dead, even if no shot reaches it. Shift lets go of it, but the game
then takes the nearest one again. So to leave a mob, the cursor goes aside, which drops the lock and turns the gear, until
the wanted mob is the nearest one in front; then the cursor goes back to the middle. Only the mouse and Shift are used.

Who did the most damage to a mob gets its items, whoever fired last. So a mob is left
- if no shot hurts it: it is too far away, or something is in between,
- if somebody else did so much damage that it cannot be won any more,
- if it is won already, and somebody else is about to finish it.

Field only reads the game. Hunt decides, and works the pad. Measured on the live client on 2026-12-31.
"""
from __future__ import annotations

import math
import struct
from collections import deque
from statistics import median

from acetrainer.bag import tree
from acetrainer.game import CAMERA_NAME, CAMERA_SLOT, GameError, _is_address, _pointer, is_a, slot
from acetrainer.threats import SCENE_NAME, SCENE_SLOT

SHIFT = 0x2A
MOB = b".?AVCMonsterData@@\0"
POS, HP, HP_MAX = 48, 3172, 3216        # in a mob; the place in the ship, too
SHIP_TARGET, SHIP_WEAPONS = 3768, (7464, 7472)      # in the ship: pointers to the locked mob, and to the two weapons
WEAPON_ITEM, ITEM_INFO, ITEM_COUNT, INFO_RANGE = 80, 32, 64, 106     # from a weapon to the shots it has, and to its range
SCENE_MOBS, VIEW = 192, 80              # in the scene: std::map of all mobs around; in the camera: view matrix

REACH = 1.95                            # so many times its range a weapon really hits, with the siege skill on
RATE = 9000.0                           # damage per second, until it is known
LOOK = 0.05                             # seconds between looks at all mobs. The locked one is looked at each time
WINDOW, SLOW = 14, 2.0                  # shots after which it is seen whether they hurt; for a slow weapon, seconds
HURTS = 0.25                            # share of the usual damage below which something is in between
REMEMBER, MOVING = 300.0, 6.0           # seconds a mob that cannot be hurt is left alone: one that stands still; one that moves
STILL = 5.0                             # metres
WON = 0.52                              # share of its life that is enough, whatever the others do
BUSY = 0.5, 1500.0                      # somebody else fires at it: hit it this many seconds ago, and damage per second
THEIRS = 5.0                            # seconds after which a mob is not theirs any more, if they stopped
ENDLESS = 60.0                          # seconds a mob may take. Nobody wins one of millions alone
TURN, COST = 260.0, 0.08                # degrees per second, and seconds on top, to choose what is quickest
STEP = 5                                # degrees between the directions that are looked at
EXACT, LATE = 3.0, 1.2                  # degrees at which it points well enough; seconds after which it has to do anyway
SPEEDS = (45, 0.8), (20, 0.4), (9, 0.2), (0, 0.1)       # degrees still to go -> cursor, share of half the window. The
#                                         game drops the lock from 0.06 on
SETTLE, THINK, EMPTY = 0.07, 0.1, 0.15  # seconds after a turn until the lock is looked at; between two decisions; without a mob
MISSED = 3.0                            # seconds a mob is not tried again after another one was locked on instead


def turned(a):
    return (a + 180) % 360 - 180


class Field:
    """Reads what is around the gear."""

    def __init__(self, mem, ship):
        self.mem, self.ship = mem, ship
        self._base, self._size = mem.module()
        self._scene_at, self._camera_at = slot(mem, SCENE_SLOT, SCENE_NAME), slot(mem, CAMERA_SLOT, CAMERA_NAME)
        for at, name in (self._scene_at, SCENE_NAME), (self._camera_at, CAMERA_NAME):
            if not is_a(mem, self._base, self._size, _pointer(mem, at), name):
                raise GameError(f"The game's {name[4:-3].decode()} is not at its known place.")
        for mob in self._all():
            if not is_a(mem, self._base, self._size, mob, MOB):
                raise GameError("The game's list of mobs is not at its known place.")
            break
        self.view()

    def _all(self):
        return tree(self.mem, _pointer(self.mem, self._scene_at) + SCENE_MOBS)

    def _int(self, at):
        return struct.unpack("<i", self.mem.read(at, 4))[0]

    def _place(self, one):
        return struct.unpack("<3f", self.mem.read(one + POS, 12))

    def here(self):
        return self._place(self.ship)

    def locked(self):
        """What is locked on, or 0."""
        return _pointer(self.mem, self.ship + SHIP_TARGET)

    def hp(self, mob):
        return self._int(mob + HP)

    def mobs(self):
        """{which: (what it has left, what it has at most, place)}"""
        out = {}
        for mob in self._all():
            try:
                hp, most, place = self._int(mob + HP), self._int(mob + HP_MAX), self._place(mob)
            except GameError:                   # gone just now
                continue
            if 0 < most and hp <= most and all(map(math.isfinite, place)):
                out[mob] = hp, most, place
        return out

    def view(self):
        """(heading in degrees, how far it looks up: -1 to 1)"""
        m = struct.unpack("<16f", self.mem.read(_pointer(self.mem, self._camera_at) + VIEW, 64))
        if not abs(math.hypot(m[2], m[6], m[10]) - 1) < 0.01:
            raise GameError("The view cannot be read.")
        return math.degrees(math.atan2(m[2], m[10])), m[6]

    def _item(self, i):
        weapon = _pointer(self.mem, self.ship + SHIP_WEAPONS[i])
        item = _pointer(self.mem, weapon + WEAPON_ITEM) if _is_address(weapon) else 0
        return item if _is_address(item) else None

    def shots(self, i):
        """Shots left in a weapon."""
        item = self._item(i)
        return 0 if item is None else self._int(item + ITEM_COUNT)

    def reach(self, i):
        """Metres, or inf if not known."""
        item = self._item(i)
        info = _pointer(self.mem, item + ITEM_INFO) if item else 0
        metres = struct.unpack("<H", self.mem.read(info + INFO_RANGE, 2))[0] if _is_address(info) else 0
        return metres * REACH or math.inf


class Mob:
    def __init__(self, hp, most, place, before=None):
        self.hp, self.most, self.place, self.home = hp, most, place, place
        self.own = 0.0                      # damage done by this gear
        self.rate, self.hit_at = 0.0, -math.inf     # of the others: damage per second, and when they last hit it
        self.until = 0.0                    # left alone until then, as no shot hurts it
        if before and before.stands and math.dist(before.home, place) < STILL:
            self.until = before.until       # the next one at the same place

    @property
    def others(self):
        return max(0.0, self.most - self.hp - self.own)

    @property
    def stands(self):
        return math.dist(self.place, self.home) < STILL


class Hunt:
    """step() as often as possible while the gear fires. True: it turns now, so nothing else may use the pad."""

    def __init__(self, steal=True):
        self.steal = steal                  # also take mobs that others fire at
        self.field, self.main = None, 0     # main: the weapon that is counted, 0 left, 1 right
        self.mobs, self.looked_at, self.here = {}, -math.inf, (0.0, 0.0, 0.0)
        self.locked, self.since, self.at, self.count = 0, 0.0, 0.0, None     # at: the last look at the locked one
        self.fired, self.before, self.began = 0, 0, 0.0      # the shots being judged: how many, its life before, since when
        self.per_shot, self.hit = deque(maxlen=15), None     # damage of one
        self.rate, self.reach = RATE, math.inf
        self.turn, self.think_at, self.settled = None, 0.0, 0.0      # turn: (heading, mob, since when)
        self.aimed = None                   # the mob of the last turn, until it is seen what was locked on
        self.turns, self.won, self.lost, self.why = 0, 0, 0, {}      # why: reason -> how often a mob was left

    def step(self, field, main, pad, now):
        if field is not self.field or main != self.main:
            self.field, self.main, self.count = field, main, None
            self.reach = field.reach(main)
        mob = self._look(now)
        if self.turn:
            return self._steer(pad, now)
        if now < self.settled:
            return False
        why, aimed, self.aimed = self._verdict(mob, now), self.mobs.get(self.aimed), None
        if why and aimed and aimed is not mob:
            aimed.until = max(aimed.until, now + MISSED)
        if not why or now < self.think_at:
            return False
        self.think_at = now + THINK
        best = self._best(now)
        if best is None:
            return False                        # nothing better is around
        turning = COST + SETTLE + abs(turned(best[0] - field.view()[0])) / TURN
        if why in ("won", "lost") and mob.hp < turning * (self.rate + mob.rate):
            return False                        # it is dead before the gear has turned
        self.turn = *best, now
        self.turns, self.why[why] = self.turns + 1, self.why.get(why, 0) + 1
        for name in "left", "right":
            pad.button(name, False)
        self._steer(pad, now)
        pad.tap(SHIFT)
        return True

    def pause(self):
        """Something else uses the pad now."""
        self.turn = self.count = None

    # what is going on
    def _look(self, now):
        """Count who does how much damage. Gives the locked mob, or None."""
        field = self.field
        locked, count = field.locked(), field.shots(self.main)
        fired = max(0, self.count - count) if self.count is not None else 0
        self.count = count
        if now - self.looked_at >= LOOK:
            seconds, self.looked_at = min(now - self.looked_at, 1.0), now
            self.here, seen = field.here(), {}
            for which, (hp, most, place) in field.mobs().items():
                mob = self.mobs.get(which)
                if mob is None or hp > mob.hp:
                    mob = Mob(hp, most, place, mob)
                mob.place = place
                if which != locked or which not in self.mobs or mob is not self.mobs[which]:
                    self._fell(mob, hp, 0, seconds, now)
                seen[which] = mob
            self.mobs = seen
        mob = self.mobs.get(locked)
        if locked != self.locked:
            self.locked, self.since, self.at = locked, now, now
            self._judge_from(mob, now)
        if mob:
            hp = field.hp(locked)
            if hp > mob.hp:                     # another one at the same place in memory
                mob = self.mobs[locked] = Mob(hp, mob.most, mob.place, mob)
                self._judge_from(mob, now)
            self.fired += fired
            self._fell(mob, hp, fired, now - self.at, now)
            self.at = now
        return mob

    def _judge_from(self, mob, now):
        self.fired, self.before, self.began = 0, mob.hp if mob else 0, now

    def _fell(self, mob, hp, fired, seconds, now):
        fell, mine = mob.hp - hp, 0.0
        if fired:
            mine = min(fell, fired * self.hit * 1.25) if self.hit else fell
        mob.own += mine
        if fell - mine > 250:
            mob.hit_at = now
        seconds = max(seconds, 0.004)
        mob.rate += min(1.0, seconds / 0.8) * ((fell - mine) / seconds - mob.rate)
        if hp <= 0 < mob.hp and mob.own > 0:
            if mob.own >= mob.others:
                self.won += 1
            else:
                self.lost += 1
        mob.hp = hp

    # whether it is worth it
    def _far(self, mob):
        return math.dist(mob.place, self.here)

    def _bad(self, mob, now):
        """Why a mob is not worth a shot, or ''."""
        if mob.hp <= 0:
            return "dead"
        if self._far(mob) > self.reach:
            return "too far"
        if now < mob.until:
            return "not hurt"
        if mob.own > WON * mob.most:
            busy = now - mob.hit_at < BUSY[0] and mob.rate > BUSY[1]
            return "won" if self.steal and busy else ""
        seconds = mob.hp / (self.rate + mob.rate)
        if seconds > ENDLESS:
            return "too big"
        if mob.others + mob.rate * seconds > mob.own + self.rate * seconds:
            return "lost"
        if not self.steal and mob.others > mob.own and now - mob.hit_at < THEIRS:
            return "theirs"
        return ""

    def _verdict(self, mob, now):
        """Why the locked mob has to be left, or ''."""
        if mob is None:
            return "none" if now - self.since > EMPTY else ""
        why = self._bad(mob, now)
        if why == "dead":
            return ""                           # the game takes the next one by itself
        if self.fired >= WINDOW or self.fired >= 2 and now - self.began > SLOW:
            fell, usual = self.before - mob.hp, self.fired * (self.hit or 0)
            hurts = fell > HURTS * usual
            if hurts:
                self.per_shot.append(fell / self.fired)
                if len(self.per_shot) >= 3:
                    self.hit = median(self.per_shot)
                self.rate += 0.3 * (min(fell, usual or fell) / max(now - self.began, 0.05) - self.rate)
                self.reach = max(self.reach, self._far(mob))
            elif not why and self.before > usual / 2:       # else there was not enough left to tell
                mob.until, why = now + (REMEMBER if mob.stands else MOVING), "not hurt"
            self._judge_from(mob, now)
        return why

    def _best(self, now):
        """(heading, mob) at which the game would lock on to what is quickest to win, or None."""
        heading, up = self.field.view()
        flat = math.sqrt(max(0.0, 1 - up * up))
        near = sorted((self._far(mob), which) for which, mob in self.mobs.items() if mob.hp > 0)
        good = {which for _, which in near if which != self.locked and not self._bad(self.mobs[which], now)}
        if not good:
            return None
        places = []
        for _, which in near:
            x, y, z = (a - b for a, b in zip(self.mobs[which].place, self.here))
            places.append((x * flat, y * up, z * flat, which))

        def first(degrees):
            s, c = math.sin(math.radians(degrees)), math.cos(math.radians(degrees))
            return next((which for x, y, z, which in places if x * s + y + z * c > 0), None)

        found, best = [first(degrees) for degrees in range(0, 360, STEP)], None
        for i, which in enumerate(found):
            if which in good and found[i - 1] in good and found[(i + 1) % len(found)] in good:      # not at the very edge
                mob = self.mobs[which]
                cost = COST + abs(turned(i * STEP - heading)) / TURN + mob.hp / (self.rate + mob.rate)
                if best is None or cost < best[0]:
                    best = cost, i * STEP, which
        return best and best[1:]

    def _steer(self, pad, now):
        heading, which, since = self.turn
        off = turned(heading - self.field.view()[0])
        if abs(off) >= EXACT and now - since <= LATE:
            pad.cursor(math.copysign(next(x for degrees, x in SPEEDS if abs(off) > degrees), off), 0)
            return True
        pad.cursor(0, 0)
        self.turn, self.settled, self.aimed = None, now + SETTLE, which
        return False
