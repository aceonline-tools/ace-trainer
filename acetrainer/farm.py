"""Farming with an A-gear: land at the spot, switch the siege skill on, and keep firing from the ground.

GearReader only reads the game: the worn weapons, the skills in use and the quick slots. Farm does the pressing through
the pad. Places in memory were measured on the live client on 2026-12-30 and fit the 4.6 source.
"""
from __future__ import annotations

import math
import struct
from typing import NamedTuple, Optional

from acetrainer.bag import MAIN, MAIN_SLOT, UID, WEAPON_PLACES, Wear, clean, tree
from acetrainer.flight import KEY_S, Stopped, circle
from acetrainer.game import LANDED, GameError, _is_address, _pointer, is_a, slot
from acetrainer.pilot import Pilot
from acetrainer.prey import Hunt

SKILLS, WEAPON, SLOTS = b".?AVCSkill@@\0", b".?AVCWeaponItemInfo@@\0", b".?AVCINFGameMainQSlot@@\0"
SHIP_SKILLS, SHIP_WEAPONS = 7320, (7464, 7472)      # in the ship: pointers to its skills, and to the two weapons
WEAPON_ITEM, HEAT = 80, 104            # in a weapon: pointer to its item, or 0; double, seconds of fire until it overheats
TIMER = 112                             # in a weapon: double, seconds since its last shot; stops when the next one may come
ITEM_INFO, ITEM_COUNT, INFO_NAME = 32, 64, 9
ALL_SKILLS = 8                          # in the skills: std::map of them
SKILL_NUM, SKILL_REST, SKILL_STEP, SKILL_ON = 24, 88, 120, 124      # in one: number; double, ms to its next use; step; in use
COOLING = 5                             # the step after use, until it can be used again
IN_AIR = 3794                           # in the ship: 0 on the ground, where State.phase is 0 as in the air
MAIN_SLOTS = 360                        # in the game's window manager: pointer to the quick slots
ICONS, MAIN_ICONS, ITEM_ICONS, ICON_NUM = b".?AVCINFSkill@@\0", 456, 88, 8       # the icons of what is in use: pointer in the
#                                         window manager; in them a vector of the items; in one: its number
MOB, SHIP_TARGET, MOB_HP, POS = b".?AVCMonsterData@@\0", 3768, 3172, 48     # the mob that is locked on: pointer in the ship; what
#                                         it has left; place of either
FIRST_SLOT, SLOT_SIZE, PAGE = 88, 80, 4172          # in the quick slots: number of the item, one after the other; page
PAGES, ON_PAGE = 5, 10

SIEGE, SHIELD, BOX = 7820050, 7821060, 7009230
NAMES = {SIEGE: "Tấn Công Toàn Diện", SHIELD: "Chống VK cao cấp", BOX: "Hộp Đạn"}
PET_SKILLS, PET_SUPPLIES = 7032510, 7032500         # the two sockets of the pet. Their keys switch them on, and off again
PET = {PET_SKILLS: "Auto skills", PET_SUPPLIES: "Auto supplies"}
WORN, NOTHING = 0, None                 # what a button fires: whatever is worn, nothing, or else the weapon with this uid
BUTTONS = "left", "right"
KEYS = range(0x02, 0x0C)                # scan codes of 1 to 9 and 0
KEY_C, TAB, SHIFT = 0x2E, 0x0F, 0x2A
FLYING = 0                              # State.phase, also a moment after landing

LANDINGS, LAND_AGAIN = 12, 3.5          # presses of C, and seconds between them
LOWER, STEEP, DIVE = 120.0, 0.4, 8.0    # the game lands only from less than 180 m above the ground. So if C did nothing, it
#                                         circles down by this many metres first, this steeply, for this many seconds at most
SINKING = 90.0                          # seconds for one landing
SETTLE = 1.0                            # seconds on the ground before anything is pressed, so that the view is there
SWITCH = 4.0                            # seconds for the siege skill to come on
SIEGES = 3                              # tries, if it was never seen on. An odd number, as each press may switch it
AGAIN = 5.0                             # seconds between presses of another skill that should be on
LOW = 100, 0.15                         # shots, and share of the most seen, at which an ammo box is used
QUIET = 0.5                             # seconds after a key before the next one; the gear is read again meanwhile
UNSEEN = 1.0                            # seconds until the mobs are looked at again after they could not be read
UNREAD = 15.0                           # seconds without the gear being read
REST, REST_SHARE = 1.5, 0.3             # let go with this many seconds, or this share, of fire left: a weapon must never
#                                         overheat, even if this program is held up for a moment while the button is down.
#                                         It costs nothing, as the bursts are as long there as further down
BURST = 0.25                            # fire again once this share of all its fire is back. The game cools evenly, a weapon
#                                         in 10 s from hot to cold, so short rests fire as much as long ones, but the mobs
#                                         never get a long silence. Much shorter: each press may cost a moment to warm up
COOL, HOT = 0.95, 0.3                   # a share that counts as cold; seconds of fire left that count as overheated: then the
#                                         game does not fire again before it is cold
STEADY = 0.3                            # seconds without getting colder after which a weapon is cold, at the start
DEAF = 0.7                              # seconds the button is down without the weapon getting warmer: press it again.
#                                         The game takes a press as choosing the target of a skill that waits for one
HELD_UP = 0.15                          # seconds without a look at the timers after which the button is simply held down
LEAD = 0.02                             # seconds before a shot may come at which the button goes down: a bit more than a frame
MISSED = 0.08                           # seconds the button is down without a shot that may come: the game did not take the press
STILL = 0.06                            # seconds, longer than a frame, after which the timer of a weapon stands still
ASIDE = 0.01                            # share of half the window. Windows makes a double click of two presses at one place,
#                                         and the game does not fire then. So the cursor is a bit left and right of the middle by turns
LET_GO = 0.3                            # seconds after which a weapon that was let go has to be silent
UNHURT, KNOWN = 2.0, 0.4                # Shift, once the target was fired at for this many seconds without losing anything: it is
#                                         too far away, or behind a hill. The game keeps a target until it is dead; Shift lets
#                                         go of it, and the game then takes another, not always the nearest. Second: if that
#                                         one was skipped just before, or is as far away as others were in vain
FARTHER = 1.1                           # in vain because of the distance: if none was hurt so far away, by this factor
FORGET, UNLOCK = 15.0, 0.7              # seconds until a skipped one gets a full try again; seconds between two Shifts
NO_HITS = 60.0                          # seconds of targets that lose nothing after which it is said
SOCKETS = 3                             # presses for a socket of the pet, if it does not come on
WEARS = 3                               # tries to put a weapon on
CHANGED = 1.0                           # seconds after that before the weapons are looked at again
NO_SHOTS = 20.0                         # seconds without a shot after which it is said


class Plan(NamedTuple):
    """What the player chose."""
    distance: float = 1_000_000         # metres, for the camera
    fire: tuple = (WORN, WORN)          # what the left and the right button fire
    use: tuple = (*NAMES, *PET)
    steal: bool = True                  # also shoot mobs that other players fire at


class Weapon(NamedTuple):
    name: str
    shots: int
    heat: float = 0.0                   # seconds it can still fire before it overheats; always 0 if it never does
    uid: int = 0


class Target(NamedTuple):
    mob: int                            # which one it is
    hp: int
    far: float                          # metres


class Gear(NamedTuple):
    weapons: tuple                      # Weapon that the left and the right button fire, or None
    using: frozenset                    # numbers of the skills in use, without their level
    slots: tuple                        # numbers of what is on the quick slots, page by page; 0: empty
    page: int                           # the one that is shown
    cooling: frozenset = frozenset()    # numbers of the skills that cannot be used again yet
    on_ground: bool = False
    target: Optional[Target] = None     # the mob the game has locked on; None: none, or not known
    pet: Optional[frozenset] = None     # numbers of the pet's sockets that are on; None: not known
    kills: int = 0                      # mobs that died while they were locked on, since this was read first

    def key(self, number):
        """What is written on the key for it, "" if it is on no quick slot. The page shown now comes first."""
        found = self.place(number)
        return "" if found is None else f"{(found[1] + 1) % 10}, page {found[0] + 1}"

    def place(self, number):
        """(page, key from 0 to 9), or None."""
        found = [divmod(i, ON_PAGE) for i, one in enumerate(self.slots) if one == number]
        return min(found, key=lambda at: (at[0] - self.page) % PAGES, default=None)


class GearReader:
    def __init__(self, mem, ship):
        self.mem, self.ship = mem, ship
        self._base, self._size = mem.module()
        self._prey, self._kills = None, 0       # the mob that was locked on and alive
        self.read()

    def _at(self, address, name):
        found = _pointer(self.mem, address)
        if not is_a(self.mem, self._base, self._size, found, name):
            raise GameError(f"The game's {name[4:-3].decode()} is not at its known place.")
        return found

    def _weapon(self, at):
        if not _pointer(self.mem, self.ship + at):
            return None
        blob = self.mem.read(self._at(self.ship + at, WEAPON), HEAT + 8)
        item = struct.unpack_from("<Q", blob, WEAPON_ITEM)[0]
        heat = struct.unpack_from("<d", blob, HEAT)[0]
        if not _is_address(item):
            return None
        info, count = _pointer(self.mem, item + ITEM_INFO), struct.unpack("<i", self.mem.read(item + ITEM_COUNT, 4))[0]
        if not _is_address(info) or not 0 <= count < 1_000_000 or not 0 <= heat < 600:
            raise GameError("The weapons cannot be read.")
        name = clean(self.mem.read(info + INFO_NAME, 80).split(b"\0")[0])
        return Weapon(name, count, heat, _pointer(self.mem, item + UID))

    def timer(self, i):
        """Seconds since the last shot of a weapon, or None if not known. Quick, for a look every few ms."""
        try:
            weapon = _pointer(self.mem, self.ship + SHIP_WEAPONS[i])
            timer = struct.unpack("<d", self.mem.read(weapon + TIMER, 8))[0] if _is_address(weapon) else -1
        except GameError:
            return None
        return timer if 0 <= timer < 60 else None

    def _skills(self):
        """Numbers of the skills in use, and of those that are cooling down."""
        using, cooling = set(), set()
        for one in tree(self.mem, self._at(self.ship + SHIP_SKILLS, SKILLS) + ALL_SKILLS):
            blob = self.mem.read(one, SKILL_ON + 1)
            number = struct.unpack_from("<I", blob, SKILL_NUM)[0] // 10 * 10
            if blob[SKILL_ON]:
                using.add(number)
            elif struct.unpack_from("<i", blob, SKILL_STEP)[0] == COOLING and number != SIEGE:      # that one stays so
                cooling.add(number)
        return frozenset(using), frozenset(cooling)

    def _pet(self, main):
        """Numbers of the pet's sockets that are on. They have an icon as long as they are."""
        start, end = struct.unpack("<2Q", self.mem.read(self._at(main + MAIN_ICONS, ICONS) + ITEM_ICONS, 16))
        if start == end:
            return frozenset()
        if not _is_address(start) or not 0 < end - start <= 800 or (end - start) % 8:
            return None
        icons = struct.unpack(f"<{(end - start) // 8}Q", self.mem.read(start, end - start))
        numbers = {struct.unpack("<I", self.mem.read(i + ICON_NUM, 4))[0] for i in icons if _is_address(i)}
        return frozenset(numbers & PET.keys())

    def _hp(self, mob):
        """What a mob has left, or None if there is no mob at this place."""
        if not is_a(self.mem, self._base, self._size, mob, MOB):
            return None
        return struct.unpack("<i", self.mem.read(mob + MOB_HP, 4))[0]

    def _target(self):
        """The mob that is locked on, or None."""
        # The game goes to the next one at once, but a dead one stays in memory for a second, with nothing left.
        if self._prey:
            try:
                left = self._hp(self._prey)
            except GameError:
                left = None
            if left is not None and left <= 0:
                self._prey, self._kills = None, self._kills + 1
        mob = _pointer(self.mem, self.ship + SHIP_TARGET)
        hp = self._hp(mob)
        if hp is None:
            return None                         # none, or another player
        if hp > 0:
            self._prey = mob
        far = math.dist(*(struct.unpack("<3f", self.mem.read(one + POS, 12)) for one in (self.ship, mob)))
        return Target(mob, hp, far)

    def read(self):
        main = self._at(slot(self.mem, MAIN_SLOT, MAIN), MAIN)
        blob = self.mem.read(self._at(main + MAIN_SLOTS, SLOTS), PAGE + 4)
        page = struct.unpack_from("<i", blob, PAGE)[0]
        if not 0 <= page < PAGES:
            raise GameError("The quick slots cannot be read.")
        slots = tuple(struct.unpack_from("<I", blob, FIRST_SLOT + SLOT_SIZE * i)[0] for i in range(PAGES * ON_PAGE))
        using, cooling = self._skills()
        return Gear(tuple(map(self._weapon, SHIP_WEAPONS)), using, slots, page, cooling,
                    self.mem.read(self.ship + IN_AIR, 1) == b"\0", self._target(), self._pet(main), self._kills)


def problem(plan, gear, weapons):
    """Why this plan cannot be followed, or "". weapons: those in the bag, or None if that is not known."""
    if SIEGE in plan.use and not gear.place(SIEGE):
        return f"Put {NAMES[SIEGE]} on a quick slot, then press Home."
    for name, place, uid, worn in zip(BUTTONS, WEAPON_PLACES, plan.fire, gear.weapons):
        if uid and weapons is not None and not (worn and worn.uid == uid) \
                and not any(i.uid == uid and i.place == place for i in weapons):
            return f"The weapon you chose for the {name} button is not in your bag any more. Choose another one."
    return ""


class Heat:
    """When to let go of a weapon, so that it does not overheat, and when its button has to be pressed again."""

    def __init__(self):
        self.before, self.shots_before, self.fell_at = 0.0, 0, None
        self.full = self.last = 0.0
        self.changed_at, self.enough = None, float("inf")      # enough: fire left at which it fires again
        self.held, self.up_at, self.shots = False, None, None   # up_at: when its button was let go; shots: a bit later
        self.resting = self.new = True      # new: how much a cold one has is not known yet, so it has to cool down first
        self.overheated = 0

    def may_fire(self, weapon, now):
        self.full = max(self.full, weapon.heat)
        if not self.full:
            return True                         # it has no heat
        if weapon.heat != self.last or not self.resting or self.changed_at is None:
            self.changed_at = now
        if weapon.heat <= HOT < self.last:
            self.overheated += 1
        self.last = weapon.heat
        if self.resting:
            if weapon.heat <= HOT:
                self.enough = COOL * self.full
            # as cold as it gets, although it had more before: a skill changed how long it can fire
            stuck = now - self.changed_at > (STEADY if self.new else 1.0)
            if stuck:
                self.full, self.new = weapon.heat, False
            self.resting = not stuck and weapon.heat < self.enough
        else:
            low = max(REST, REST_SHARE * self.full)
            self.resting = weapon.heat <= low
            self.enough = COOL * self.full if weapon.heat <= HOT else min(COOL * self.full, low + BURST * self.full)
        return not self.resting

    def deaf(self, weapon, held, now):
        """True if the button is down, but the game does not fire."""
        fell = weapon.heat < self.before or weapon.shots < self.shots_before
        self.before, self.shots_before = weapon.heat, weapon.shots
        if not held or fell or not self.full or self.fell_at is None:
            self.fell_at = now
        if now - self.fell_at <= DEAF:
            return False
        self.fell_at = now
        return True

    def clings(self, weapon, held, now):
        """True if the button was let go, but the game goes on firing: a panel got to know of it instead of the ship."""
        if held:
            self.held, self.up_at, self.shots = True, None, None
        elif self.up_at is None:
            self.up_at = now if self.held else None     # if it was never held, the player may be the one who fires
        elif now - self.up_at > LET_GO:
            if self.shots is not None and weapon.shots < self.shots:
                self.up_at, self.shots = now, None      # look again after the next try
                return True
            self.shots = weapon.shots
        return False


class Trigger:
    """When the button of a weapon has to be down, looked at every few ms.

    The game warms a weapon up in each frame with the button down, and cools it in each other one. But it only looks at the
    button when the next shot may come. So the button is up between two shots. That costs no shot, and the weapon cools more
    than it warms up.
    """

    def __init__(self):
        self.gap = 0.0                      # seconds between two shots
        self.timer, self.since = None, 0.0  # since: when it changed
        self.pressed = None                 # when the button went down

    def down(self, timer, now):
        """timer: seconds since the last shot, as the game counts them, or None if not known."""
        if timer is None:
            return True
        if timer != self.timer:
            self.timer, self.since = timer, now
        elif now - self.since > STILL or timer > self.gap:
            self.gap = timer                # it stops when the next shot may come, or when the game hangs: then it gets higher
            #                                 again soon. Only what is seen twice counts, as the game may be changing it just now
        if timer < self.gap - LEAD:
            self.pressed = None
            return False
        if self.pressed is None:
            self.pressed = now
        waited = now - max(self.since, self.pressed)
        if waited > MISSED + LEAD:          # it was up long enough for the game to see it
            self.pressed = now
        return waited <= MISSED


class SiegeOff:
    """Switches the siege skill off: while it is on, the game neither opens the bag nor takes off."""

    def __init__(self, now):
        self.presses, self.tabs, self.due = 0, 0, now

    def step(self, gear, pad, now):
        """True once it is off. Raises Stopped if it stays on."""
        if SIEGE not in gear.using:
            self.presses = self.tabs = 0
            return True
        if now < self.due:
            return False
        place = gear.place(SIEGE)
        if place is None or self.presses >= SIEGES or self.tabs > 4 * PAGES:
            raise Stopped(f"{NAMES[SIEGE]} does not go off. Switch it off, then press Home.")
        if place[0] != gear.page:
            self.tabs, self.due = self.tabs + 1, now + QUIET
            pad.tap(TAB)
        else:
            self.presses, self.due = self.presses + 1, now + SWITCH
            pad.tap(KEYS[place[1]])
        return False


class Farm:
    """step() gives what to show. Raises Stopped, with everything released, when it cannot go on without the player."""

    def __init__(self, plan, now, note, bag=lambda: None, field=lambda: None):
        """bag: gives the bag.Bag, or None while there is none. field: the prey.Field, or None: then Shift alone has to do."""
        self.hunt, self.field, self.hunting = Hunt(plan.steal), field, False      # hunting: it chooses the mobs
        self.hunt_at = now                  # not before this, as it could not be read
        self.main = None                    # 0 left, 1 right: whose shots tell who hurts a mob
        self.plan, self.note, self.pilot, self.bag = plan, note, Pilot(), bag
        self.wearing, self.wears = None, 0  # the bag.Wear that is going on, and how many there were
        self.off = SiegeOff(now)
        self.landed_at = None               # None: not on the ground
        self.presses, self.next_press, self.sinking = 0, now + 1.0, None
        self.floor = self.dive_until = None     # height to come down to before the next press, and when to press anyway
        self.quiet = now                    # no key before this
        self.target, self.tried, self.looked_at = None, 0.0, now    # tried: seconds it was fired at without being hurt
        self.skipped, self.unlock_at, self.unlocks = {}, now, 0     # skipped: mob -> when
        self.kills, self.killed = None, 0   # what the Gear said last; mobs killed since the start
        self.missed = 0.0                   # seconds since any was hurt
        self.farthest, self.too_far = 0.0, math.inf     # metres to the farthest that was hurt; to the nearest that is too far
        self.sockets = dict.fromkeys(PET, 0)    # presses since it was last seen on
        self.due = {}                       # number of a skill -> when it may be pressed again
        self.sieges, self.seen, self.without = 0, False, False      # without: go on although it was never seen on
        self.tabs = self.boxes_used = 0
        self.heats, self.triggers = [Heat(), Heat()], [Trigger(), Trigger()]
        self.aside = 0.0                    # where the cursor is, from the middle
        self.firing, self.pulled_at = set(), -math.inf      # names of the buttons that fire; the last look at the timers
        self.most, self.shots, self.shot_at = [0, 0], None, now
        self.gear_at, self.called, self.said = now, False, set()

    @property
    def landed(self):
        return self.landed_at is not None

    def step(self, state, gear, boxes, pad, now, weapons=None):
        """gear: the Gear, or None while it cannot be read. boxes, weapons: in the bag, or None."""
        try:
            return self._step(state, gear, boxes, pad, now, weapons)
        except GameError as e:                  # mostly the game window going to the back just now
            pad.release()
            return str(e)
        except BaseException:
            pad.release()
            raise

    def _step(self, state, gear, boxes, pad, now, weapons):
        self.gear_at, self.firing = now if gear else self.gear_at, set()
        if state.hp <= 0 or gear is None or not pad.in_front():
            self.hunt.pause()
        if state.hp <= 0:
            pad.release()
            return "The gear died."
        if not pad.in_front():
            pad.release()
            if not self.called:
                self.called = True
                pad.beep()
            self.next_press, self.wearing = max(self.next_press, now + 1.0), None
            return "Click into the game."
        self.called = False
        if gear is None:
            pad.release()
            if now - self.gear_at > UNREAD:
                raise Stopped("The weapons and quick slots cannot be read, so farming is not possible.")
            return "Looking at the weapons and quick slots."
        trouble = "" if self.wearing else problem(self.plan, gear, weapons)
        if trouble:
            raise Stopped(trouble)
        if state.phase != LANDED and not (state.phase == FLYING and gear.on_ground):
            return self._land(state, pad, now)
        if not self.landed:
            self.note(f"landed at {[round(v) for v in state.pos]}, C pressed {self.presses} times")
            self.landed_at = self.shot_at = now
            self.presses, self.sinking, self.sieges, self.without = 0, None, 0, False
        pad.hold(KEY_S, False)
        if now - self.landed_at < SETTLE:
            pad.cursor(0, 0)
            return "Landed."
        if self._wear(gear, pad, now):
            self.hunt.pause()
            return "Changing the weapon."
        if not self.hunt.turn:
            pad.cursor(self.aside, 0)
        if not self._siege(gear, pad, now):
            pad.button("left", False)
            pad.button("right", False)
            self.hunt.pause()
            return f"Switching {NAMES[SIEGE]} on."
        if self.hunt.turn:
            return self._say(gear, boxes, now)      # pull() lets go of it
        for name, wanted, weapon, heat in zip(BUTTONS, self.plan.fire, gear.weapons, self.heats):
            fire = wanted is not NOTHING and weapon is not None and weapon.shots > 0 and heat.may_fire(weapon, now)
            if heat.overheated:
                self._call(name, f"the {name} weapon overheated")
            if weapon and heat.deaf(weapon, fire, now):
                fire = False                    # pressed again in the next step
            if fire:
                self.firing.add(name)
            if not fire or not heat.full or now - self.pulled_at > HELD_UP:     # else pull() does it
                pad.button(name, fire)
            if weapon and heat.clings(weapon, fire, now):
                self._call(f"{name} clings", f"the game went on firing the {name} weapon, so the cursor left the window")
                pad.leave(name)
        self._watch(gear, self.firing, now)
        if now >= self.quiet and not self._unlock(pad, now):
            self._one_key(gear, boxes, pad, now)
        return self._say(gear, boxes, now)

    def hold_fire(self, pad):
        """Instead of step(), while something is in the way."""
        self.firing = set()
        self.hunt.pause()
        pad.button("left", False)
        pad.button("right", False)

    def pull(self, timer, pad, now):
        """Between two steps, every few ms: the button down only when a shot may come. timer: GearReader.timer"""
        if self._hunt(pad, now):
            return
        try:
            for i, name in enumerate(BUTTONS):
                if not self.heats[i].full:
                    continue
                on = self.triggers[i].down(timer(i), now)       # looked at during a rest too, as the timer stands still then
                if name in self.firing:
                    if on and name not in pad.buttons:
                        self.aside = -self.aside or ASIDE
                        pad.cursor(self.aside, 0)
                    pad.button(name, on)
            self.pulled_at = now
        except GameError:                       # the next step says why
            self.firing = set()
            pad.release()

    def _hunt(self, pad, now):
        """True while the gear turns to another mob."""
        field = self.field()
        if self.firing:
            self.main = next(i for i, name in enumerate(BUTTONS) if name in self.firing)
        elif not self.hunt.turn:
            self.hunt.pause()
            return False
        if field is None or now < self.hunt_at:
            self.hunt.pause()
            self.hunting = False
            return False
        try:
            turning = self.hunt.step(field, self.main, pad, now)
            self.hunting = True
        except GameError:                       # Shift alone has to do for a moment
            self.hunt.pause()
            self.hunting, self.hunt_at = False, now + UNSEEN
            pad.release()
            return False
        if turning:
            self.firing = set()
        return turning

    def _land(self, state, pad, now):
        if self.landed:
            self.note("not on the ground any more")
            self.landed_at, self.next_press, self.wearing, self.floor = None, now + 1.0, None, None
        pad.button("left", False)
        pad.button("right", False)
        if state.phase != FLYING:               # on the way down, or up
            pad.hold(KEY_S, False)
            pad.cursor(0, 0)
            self.sinking = now if self.sinking is None else self.sinking
            self.next_press = now + 1.0         # once it is down, C would take off again
            if now - self.sinking > SINKING:
                raise Stopped("The gear does not get to the ground.")
            return "Landing."
        self.sinking = None
        diving = self.floor is not None and now >= self.next_press \
            and state.pos[1] > self.floor and now < self.dive_until
        command = circle(self.pilot, state, STEEP if diving else 0.0)       # so that it stays at the spot
        pad.cursor(command.x, command.y)
        pad.hold(KEY_S, command.brake)
        if now >= self.next_press and not diving:
            if self.presses >= LANDINGS:
                raise Stopped(f"C was pressed {LANDINGS} times, but the gear did not land. "
                              "Record a route that ends above ground where it can land.")
            self.presses, self.next_press = self.presses + 1, now + LAND_AGAIN
            self.floor, self.dive_until = state.pos[1] - LOWER, self.next_press + DIVE
            pad.tap(KEY_C)
        return "Landing."

    def _wear(self, gear, pad, now):
        """True while a chosen weapon is being put on."""
        if self.wearing is None:
            i = next((i for i, (uid, worn) in enumerate(zip(self.plan.fire, gear.weapons))
                      if uid and not (worn and worn.uid == uid)), None)
            if i is None:
                self.wears = 0
                return False
            pad.button("left", False)
            pad.button("right", False)
            if now < self.quiet:
                return True
            if not self.off.step(gear, pad, now):
                return True
            bag = self.bag()
            if bag is None or self.wears >= WEARS:
                raise Stopped(f"The weapon for the {BUTTONS[i]} button could not be put on. "
                              "Put it on yourself, then press Home.")
            self.wears, self.heats[i], self.most[i] = self.wears + 1, Heat(), 0
            self.wearing = Wear(self.plan.fire[i], bag, now, self.note)
        try:
            if self.wearing.step(pad, now) is not None:
                self.wearing, self.quiet = None, now + CHANGED
        except GameError as e:
            self.wearing = None
            if pad.in_front():
                raise Stopped(str(e)) from None
        return True

    def _siege(self, gear, pad, now):
        """True once the siege skill is on, or if it goes on without it."""
        if SIEGE not in self.plan.use or self.without:
            return True
        if SIEGE in gear.using:
            if not self.seen:
                self.note(f"{NAMES[SIEGE]} is on")
            self.seen, self.sieges = True, 0
            self.due[SIEGE] = now + 1.5         # the list may miss it for a moment, and a press would switch it off
            return True
        if now < self.due.get(SIEGE, 0) or now < self.quiet:
            return False
        if not self.seen and self.sieges >= SIEGES:
            self.note(f"{NAMES[SIEGE]} was pressed {SIEGES} times and not seen on; firing without knowing")
            self.without = True
            return True
        if self._press(SIEGE, gear, pad, now):
            self.sieges += 1
            self.due[SIEGE] = now + SWITCH
        return False

    def _watch(self, gear, firing, now):
        """See whether the target is being hurt."""
        old, new, seconds, self.looked_at = self.target, gear.target, min(now - self.looked_at, 0.3), now
        main = next((name for name, on, w in zip(BUTTONS, self.plan.fire, gear.weapons) if on is not NOTHING and w and w.shots), None)
        self.target = new
        more, self.kills = gear.kills - (gear.kills if self.kills is None else self.kills), gear.kills
        if more > 0:
            self.killed, self.tried, self.missed = self.killed + more, 0.0, 0.0
            if old:
                self._reached(old)
        if new is None:
            return
        if old is None or new.mob != old.mob:
            self.tried = 0.0
        elif new.hp < old.hp:
            self.tried = self.missed = 0.0
            self._reached(new)
        else:
            firing = main in firing             # the weapon that fires most of the time: a rest does not count
            self.missed += seconds * firing
            self.tried += seconds * (firing or self._in_vain(now))

    def _reached(self, target):
        self.skipped.pop(target.mob, None)
        self.farthest = max(self.farthest, target.far)
        if target.far >= self.too_far:
            self.too_far = math.inf             # it is not

    def _in_vain(self, now):
        """True if it is known already that the shots will not hurt the target."""
        return self.target.far >= self.too_far or now - self.skipped.get(self.target.mob, -FORGET) < FORGET

    def _unlock(self, pad, now):
        """Shift, if the shots do not hurt the target. True if it was pressed."""
        if self.hunting or self.target is None or now < self.unlock_at:
            return False
        known = self._in_vain(now)
        if self.tried < (KNOWN if known else UNHURT):
            return False
        if not known:
            self.skipped[self.target.mob] = now
            if self.target.far > FARTHER * self.farthest > 0:
                self.too_far = self.target.far
        self.unlocks, self.unlock_at, self.quiet, self.tried = self.unlocks + 1, now + UNLOCK, now + QUIET, 0.0
        pad.tap(SHIFT)
        return True

    def _one_key(self, gear, boxes, pad, now):
        """Press the most urgent key, if any."""
        wanted = []
        if BOX in self.plan.use and boxes != 0 and self._low(gear):
            wanted.append((BOX, 3.0))
        if SHIELD not in gear.using:
            wanted.append((SHIELD, AGAIN))
        for number in PET if gear.pet is not None else ():
            if number in gear.pet:
                self.sockets[number] = 0
            elif self.sockets[number] < SOCKETS:
                wanted.append((number, AGAIN))
        for number, pause in wanted:
            if number in self.plan.use and number not in gear.cooling and gear.place(number) \
                    and now >= self.due.get(number, 0):
                if self._press(number, gear, pad, now):
                    self.due[number] = now + pause
                    self.boxes_used += number == BOX
                    if number in PET:
                        self.sockets[number] += 1
                return

    def _press(self, number, gear, pad, now):
        """True if its key was pressed. Otherwise the quick slots were turned to the next page."""
        page, key = gear.place(number)
        self.quiet = now + QUIET
        if page != gear.page:
            self.tabs += 1
            if self.tabs > 4 * PAGES:
                raise Stopped("Tab does not change the page of the quick slots.")
            pad.tap(TAB)
            return False
        self.tabs = 0
        pad.tap(KEYS[key])
        return True

    def _low(self, gear):
        low = False
        for i, weapon in enumerate(gear.weapons):
            if weapon and self.plan.fire[i] is not NOTHING:
                self.most[i] = max(self.most[i], weapon.shots)
                low = low or weapon.shots <= max(LOW[0], LOW[1] * self.most[i])
        return low

    def _say(self, gear, boxes, now):
        shots = tuple(w.shots for w, on in zip(gear.weapons, self.plan.fire) if w and on is not NOTHING)
        if shots != self.shots:
            self.shots, self.shot_at = shots, now
        text = ("No shots at the moment." if now - self.shot_at > NO_SHOTS else "Firing.")
        if self.missed > NO_HITS:
            text += " No mob is hurt here: the spot may be too far away from them, or behind a hill."
            self._call("hits", f"no mob was hurt in {NO_HITS:.0f} s of firing")
        if self.hunt.won or self.hunt.lost:
            text += f" {self.hunt.won:,} mob{'s' * (self.hunt.won != 1)} won"
            text += f", {self.hunt.lost:,} lost to others." if self.hunt.lost else "."
        elif self.killed:
            text += f" {self.killed:,} mob{'s' * (self.killed > 1)} killed."
        text += f" Ammo {' / '.join(f'{n:,}' for n in shots)}." if shots else ""
        if BOX in self.plan.use and self._low(gear):
            if boxes == 0:
                text += " No ammo box is left."
                self._call("boxes", "no ammo box left")
            elif not gear.place(BOX):
                text += f" Put {NAMES[BOX]} on a quick slot."
                self._call("slot", "the ammo box is on no quick slot")
        for number, times in self.sockets.items():
            if times >= SOCKETS and number not in (gear.pet or ()):
                text += f" The pet's {PET[number].lower()} do not come on."
                self._call(number, f"socket {number} was pressed {times} times and not seen on")
        return text

    def _call(self, key, what):
        """Note it once."""
        if key not in self.said:
            self.said.add(key)
            self.note(what)
