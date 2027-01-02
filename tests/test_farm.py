"""Farming from the ground: reading the gear, and a whole round in a fake game."""
import math
import random
import struct
import unittest
from unittest import mock

from acetrainer import farm
from acetrainer.bag import MAIN, MAIN_SLOT, PORTAL, Item, Window
from acetrainer.farm import (BOX, KEY_C, KEYS, NOTHING, PET, PET_SKILLS, PET_SUPPLIES, SHIELD, SHIFT, SIEGE, TAB, WORN, Gear,
                             GearReader, Plan, Target, Weapon)
from acetrainer.game import LANDED, GameError
from acetrainer.route import Route
from acetrainer.trip import CODES
from acetrainer.zoom import NORMAL, Look
from tests.fake import FakeGame
from tests.test_flight import CANYON, SPOT
from tests.test_shop import City
from tests.test_worker import Rig

LANDING = 4
LEFT, RIGHT, BIG, SAME = 501, 502, 601, 602     # uids: what is worn at first, and what is in the bag
SLOTS = (SIEGE, SHIELD, 7004680, 0, 0, 0, 7823050, 0, 0, BOX) + (BOX, 0, 0, 0, 0, 0, 0, 0, PET_SKILLS, PET_SUPPLIES) + (0,) * 30


STRAIGHT_ON = Route("on", 3003, [tuple(a + b * i / 30 for a, b in zip(SPOT, (3000, 200, 1500))) for i in range(31)])


class FakeFarm(FakeGame):
    """An A-gear. C lands it, and takes off again; the siege skill is a switch that only works on the ground."""

    def __init__(self, slots=SLOTS, ground=400.0, **more):
        super().__init__(**more)
        self.slots, self.ground, self.page, self.phase = list(slots), ground, 0, 0
        self.using, self.hidden = {}, False     # number -> until when; hidden: not shown in the list
        self.shots, self.full, self.boxes, self.used = [6000, 5700], [6000, 5700], 3, []
        self.rest, self.wasted = {}, 0          # skills that are cooling down; presses that did nothing
        self.can_land, self.works, self.unread, self.lifts = True, True, False, True
        self.heat = self.cool = 22.0            # seconds of fire left for the left one, and when it is cool
        self.blink, self.waits, self.deaf = 0.0, False, False
        self.swallows, self.clinging = 0, set()     # so many times a panel gets to know that a button is up; not the ship
        self.leaves = 0                             # times the cursor left the window
        self.hot, self.overheated, self.fired = False, 0, [0.0, 0.0]
        self.fired_flying = self.fired_plain = 0
        self.mobs, self.locked, self.killed = [], None, 0       # [metres to it, what it has left]; the one it fires at
        self.hurt, self.frames = 300, 0
        self.silent = self.longest = 0.0        # seconds without fire from the left one: now, and at most
        self.pet, self.pet_works = set(PET), True       # its sockets that are on; None: cannot be read
        self.open, self.last, self.wear_works, self.worn_plain = False, (-9, None), True, True
        self.loot, self.money, self.cards, self.portals, self.leads = [], 200_000_000, 0, 0, True     # leads: whether the portal item works
        self.arms = [Item(LEFT, 11, 2, True, "Rantea", 6000, 2), Item(RIGHT, 12, 4, True, "Arien", 5700, 4),
                     Item(BIG, 13, 104, False, "Tamuz Big Smash", 3500, 2), Item(SAME, 13, 127, False, "Tamuz Big Smash", 900, 2)]

    def state(self):
        s = super().state()
        return s._replace(phase=self.phase if self.t >= self.blink else 0) if s.hp > 0 else s   # as the real one

    def _frame(self):
        if self.hp <= 0:
            self.phase = 0                      # it respawns in the air
            self.using = {}
            return
        if self.phase == LANDING:
            self.pos = (self.pos[0], self.pos[1] - 45 / 60, self.pos[2])
            if self.pos[1] <= self.ground:
                self.phase, self.blink = LANDED, self.t + 0.05
        elif self.phase == 0:
            super()._frame()
            self.pos = self.pos[0], max(self.pos[1], self.ground + 20), self.pos[2]
        fires = "left" in self.buttons | self.clinging and not self.hot and not self.deaf
        if fires:
            self.heat -= 1 / 60
            if self.heat <= 0:
                self.heat, self.hot, self.overheated = 0.0, True, self.overheated + 1
        else:
            self.heat = min(self.cool, self.heat + self.cool / 600)
            self.hot = self.hot and self.heat < self.cool
        self.silent = 0.0 if fires else self.silent + 1 / 60
        self.longest = max(self.longest, self.silent)
        if self.buttons and self.phase != LANDED:
            self.fired_flying += 1
        elif self.buttons and SIEGE not in self.using:
            self.fired_plain += 1
        mob = None if self.locked is None else self.mobs[self.locked]
        if mob and mob[0] < 2200 and "left" in self.buttons and not self.hot and not self.deaf and self.frames % 20 == 0:
            mob[1] -= self.hurt
            if mob[1] <= 0:
                self.killed, self.locked, mob[1] = self.killed + 1, None, 1000      # another one comes
        self.frames += 1
        for i, name in enumerate(("left", "right")):
            if name in self.buttons | self.clinging and math.hypot(*self.at) < 0.02 and not (i == 0 and (self.hot or self.deaf)):
                self.fired[i] += 1 / 60
                self.shots[i] = max(0, self.shots[i] - 2)

    def button(self, name, on):
        if name == "left" and on and name not in self.buttons and self.waits:
            self.waits, self.deaf = False, True     # the press chose the target of a skill, it does not fire
        elif name == "left" and not on:
            self.deaf = False
        if not on and name in self.buttons and self.swallows:
            self.swallows -= 1
            self.clinging.add(name)
        elif not on and name in self.buttons:
            self.clinging.discard(name)
        super().button(name, on)

    def leave(self, name):
        self.leaves += 1
        self.clinging.clear()                   # the game looks at the real buttons then

    def tap(self, key):
        super().tap(key)
        if key == CODES["I"] or key == CODES["Esc"] and self.open:
            self.open = not self.open and SIEGE not in self.using       # as the real one
        elif key == KEY_C:
            if self.phase == 0 and self.can_land and self.pos[1] - self.ground < 180:
                self.phase = LANDING
            elif self.phase == LANDED and self.lifts and SIEGE not in self.using:       # as the real one
                self.phase, self.using = 0, {}
        elif key == SHIFT and self.locked is not None:
            order = sorted(range(len(self.mobs)), key=lambda i: self.mobs[i][0])
            self.locked = order[(order.index(self.locked) + 1) % len(order)]        # the next one
        elif key == TAB:
            self.page = (self.page + 1) % 5
        elif key in KEYS:
            number = self.slots[self.page * 10 + KEYS.index(key)]
            self.used.append(number)
            if number == SIEGE and self.phase == LANDED and self.works:
                if self.using.pop(SIEGE, None) is None:
                    self.using[SIEGE] = math.inf
            elif number == SHIELD:
                if self.rest.get(SHIELD, 0) <= self.t:
                    self.using[SHIELD], self.rest[SHIELD] = self.t + 15, self.t + 60
                else:
                    self.wasted += 1
            elif number in PET and self.pet is not None and self.pet_works:
                self.pet ^= {number}
            elif number == BOX and self.boxes:
                self.boxes, self.shots = self.boxes - 1, list(self.full)

    def read(self):
        if self.unread:
            raise GameError("no")
        self.using = {n: until for n, until in self.using.items() if until > self.t}
        if self.locked is None and self.mobs:
            self.locked = self.mobs.index(min(self.mobs))       # as the real one: for good
        left, right = (next(i for i in self.arms if i.worn and i.place == at) for at in (2, 4))
        return Gear((Weapon(left.name, self.shots[0], self.heat, left.uid),
                     Weapon(right.name, self.shots[1], 0.0, right.uid)),
                    frozenset(() if self.hidden else self.using),
                    tuple(self.slots), self.page, frozenset(n for n, until in self.rest.items() if until > self.t),
                    self.phase == LANDED, None if self.locked is None else Target(self.locked + 1, self.mobs[self.locked][1], self.mobs[self.locked][0]),
                    None if self.pet is None else frozenset(self.pet), 7 + self.killed)     # some from before

    gear = read

    # the bag
    def items(self):
        return [*self.arms, Item(1, BOX, 100, False, "Hộp Đạn", self.boxes),
                *([Item(2, 9965201, 101, False, "Vé Vào Map Cho Phép Auto (3 Tiếng)")] if self.cards else []),
                *([Item(3, PORTAL, 102, False, "Cổng Dịch Chuyển về Thành Phố", self.portals)] if self.portals else []),
                *self.loot]

    def spi(self):
        return self.money

    def window(self):
        return Window(self.open, 317, 207, 7, 0)

    def size(self):
        return (1008, 729) if self.front else None

    def click(self, x, y):
        double = self.t - self.last[0] < 0.45 and self.last[1] == (x, y)
        self.last = self.t, (x, y)
        size = self.size()
        i = next((i for i, item in enumerate(self.arms) if not item.worn and math.dist(
            self.window().spot(item.cell), (x * size[0], y * size[1])) < 3), None)
        if self.open and double and self.portals and math.dist(self.window().spot(102), (x * size[0], y * size[1])) < 3:
            assert self.phase == LANDED and not self.buttons
            self.portals -= 1
            self.map = 1051 if self.leads else self.map
        if not (self.open and double and self.wear_works and i is not None):
            return
        old = next(k for k, one in enumerate(self.arms) if one.worn and one.place == self.arms[i].place)
        new, cell = self.arms[i], self.arms[i].cell
        self.arms[i], self.arms[old] = new._replace(worn=True, cell=new.place), self.arms[old]._replace(worn=False, cell=cell)
        self.shots[0] = self.full[0] = new.count
        self.using.pop(SIEGE, None)             # as the real one
        self.worn_plain = self.worn_plain and not self.buttons


class FakeSalvos(FakeFarm):
    """The left weapon as it was recorded on the live client: salvos of 3 shots, one each 35 ms, which go on without the
    button once they have begun. Each frame with the button down warms it up, each other one cools it."""
    GAP, SIZE, FRAME, each = 0.035, 3, 1 / 64, False       # each: it needs the button for every shot

    def __init__(self, **more):
        super().__init__(**more)
        self.left, self.since, self.late, self.fires, self.shut = 0, 0.0, 0.0, 0, False
        self.hiccups, self.misses, self.presses = False, 0, 0       # misses: each so many presses, one is not taken
        self.pressed_at, self.ignored = (-9.0, (0, 0)), False       # the last press: when and where

    def run(self, seconds):                     # any length of time, not only whole frames
        self.late += seconds
        while self.late >= self.FRAME:
            self.late -= self.FRAME
            self.t += self.FRAME
            if not (self.hiccups and self.t % 5 < 0.1):     # the picture stands still
                self._frame()

    def _frame(self):
        super()._frame()
        self.heat, self.hot = self.kept if hasattr(self, "kept") else (self.heat, self.hot)
        down = "left" in self.buttons and not self.ignored
        if self.hot:
            self.heat, self.left = min(self.cool, self.heat + self.cool * self.FRAME / 10), 0
            self.hot = self.heat < self.cool
        else:
            self.heat = max(0.0, self.heat - self.FRAME) if down else min(self.cool, self.heat + self.cool * self.FRAME / 10)
            if self.heat == 0:
                self.hot, self.overheated = True, self.overheated + 1
            self.since += self.FRAME
            if self.since >= self.GAP and (self.left and (down or not self.each) or not self.left and down):
                self.left, self.since = (self.left or self.SIZE) - 1, (self.since - self.GAP) * down     # as recorded
                self.fires += 1
            self.since = min(self.GAP, self.since)
        self.kept = self.heat, self.hot

    def button(self, name, on):
        if name == "left" and on and name not in self.buttons:      # Windows makes a double click of it, which does not fire
            (at, spot), here = self.pressed_at, tuple(share * half for share, half in zip(self.at, (504, 364)))
            self.ignored = self.t - at < 0.5 and max(abs(a - b) for a, b in zip(spot, here)) <= 4
            self.pressed_at = (-9.0 if self.ignored else self.t), here
            self.presses += 1
            self.ignored = self.ignored or bool(self.misses) and self.presses % self.misses == 0
        super().button(name, on)

    def timer(self, i):
        if self.shut == "broken":
            raise ValueError("odd")
        return None if self.shut else self.since if i == 0 else 0.0

    def sleep(self, seconds):
        self.run(seconds)


class FarmTest(unittest.TestCase):
    def rig(self, plan=Plan(), at=SPOT, start=True, **game):
        rig = Rig(FakeFarm, pos=at, **game)
        rig.worker._make_bag = lambda mem, address: rig.game
        rig.zoom = mock.Mock(pid=7, status="The view is changed.")
        rig.worker._make_zoom = lambda pid: rig.zoom
        rig.worker.choose(CANYON, [CANYON])
        rig.worker.farm(plan)
        rig.run(0.1)
        if start:
            rig.worker.start()
        return rig

    def test_counts_what_was_farmed(self):
        rig = self.rig()
        game, seen = rig.game, lambda: (rig.run(3).spi, rig.worker.status.wp, rig.worker.status.spi_won, rig.worker.status.wp_won)
        game.money, game.loot = 1_900_000_000, [Item(7, 7034080, 110, False, "Hộp 3WP", 100), Item(8, 7034100, 111, False, "Hộp 300WP", 2)]
        rig.run(90, until=lambda s: s.mode == "farming")
        self.assertEqual(seen(), (1_900_000_000, 900, 0, 0))            # what was there before is not won
        game.money += 5000
        game.loot[0] = game.loot[0]._replace(count=110)
        self.assertEqual(seen(), (1_900_005_000, 930, 5000, 30))
        game.money -= 1_000_000                                         # spent: still won
        game.loot.pop()
        self.assertEqual(seen(), (1_899_005_000, 330, 5000, 30))
        game.money += 7
        self.assertEqual(seen()[2:], (5007, 30))
        rig.worker.stop()
        rig.run(1)
        game.money += 1_000_000                                         # from the warehouse, by hand
        self.assertEqual(seen()[2:], (5007, 30))                        # the last result stays to be read
        rig.worker.start()
        rig.run(90, until=lambda s: s.mode == "farming")
        self.assertEqual(seen()[2:], (0, 0))                            # a new start counts anew

    def test_a_bag_that_loads_is_not_won(self):
        rig = self.rig()
        game = rig.game
        game.loot = [Item(8, 7034100, 111, False, "Hộp 300WP", 2)]
        rig.run(90, until=lambda s: s.mode == "farming")
        rig.run(3)
        worker, state = rig.worker, rig.worker.status.state
        for where, loot in ((1051, []), (1051, game.loot), (state.map, game.loot)):     # pushed to the city and back
            game.loot = loot
            worker._bag_at = 0
            worker._look_into_bag(state._replace(map=where))
        self.assertEqual((worker.status.wp, worker.status.wp_won), (600, 0))

    def firing(self, rig, seconds=60):
        s = rig.run(seconds, until=lambda s: "Firing" in s.text)
        self.assertTrue(s.text.startswith("Firing."), s.text)
        self.assertNotIn("Ammo", s.text)                # the game shows it
        self.assertEqual((s.mode, rig.game.phase, rig.game.at), ("farming", LANDED, (0, 0)))
        self.assertIn(SIEGE, rig.game.using)
        return s

    def test_flies_lands_and_fires(self):
        rig = self.rig(at=CANYON.points[0], direction=(-1, 0, 0))
        self.assertEqual(rig.run(5).mode, "flying")
        rig.run(90, until=lambda s: s.mode == "farming")
        rig.zoom.hold.assert_not_called()                       # not before it is on the ground
        self.firing(rig)
        rig.run(1)
        rig.zoom.hold.assert_called_with(Look(distance=1_000_000), flying=True)
        self.assertLess(math.dist(rig.game.pos[::2], SPOT[::2]), 400)
        self.assertEqual(rig.game.buttons, {"left", "right"})
        rig.run(62)
        self.assertEqual(rig.game.used.count(SIEGE), 1)         # a second press would switch it off
        self.assertEqual(rig.game.pressed.count(KEY_C), 1)
        self.assertEqual((rig.game.used.count(SHIELD), rig.game.wasted), (2, 0))        # again once it can be
        self.assertEqual(set(rig.game.used), {SIEGE, SHIELD, BOX})          # the pet was on already
        self.assertEqual((rig.game.fired_flying, rig.game.fired_plain), (0, 0))
        s = rig.press("stop")
        self.assertEqual((s.mode, s.watching, rig.game.buttons, rig.game.down), ("idle", False, set(), set()))
        rig.run(0.1)
        rig.zoom.hold.assert_called_with(NORMAL, flying=True)
        self.assertTrue(any("farming ended after" in what for _, what in rig.worker.log))
        rig.worker.start()                                      # still on the ground: no C, or it would take off
        self.firing(rig, 5)
        self.assertEqual(rig.game.pressed.count(KEY_C), 1)

    def test_trouble_with_the_view_is_said(self):
        rig = self.rig()
        self.firing(rig)
        rig.zoom.status = "The game keeps undoing the change. The view is left to the game."
        self.assertIn("The view is left to the game.", rig.run(1).text)

    def test_never_overheats(self):
        rig = self.rig()
        self.firing(rig)
        rig.run(1)
        rig.game.longest = 0.0
        rig.run(25)
        self.assertLess(rig.game.longest, 3)                    # short rests
        rig.game.waits = True                                   # the next press is taken for something else
        rig.run(75)
        self.assertEqual(rig.game.overheated, 0)
        self.assertLess(rig.game.longest, 4)
        self.assertGreater(rig.game.fired[0], 62)               # of 100 s; it cools 10 s after 22 s of fire
        self.assertGreater(rig.game.fired[1], 95)               # has no heat
        rig.game.heat, rig.game.hot, rig.game.fired[0] = 0.0, True, 0.0
        rig.run(8)
        self.assertEqual(rig.game.fired[0], 0)                  # waits until it is cool
        rig.run(12)
        self.assertGreater(rig.game.fired[0], 1)
        rig.game.cool = 9.0                                     # a skill made it shorter
        rig.game.fired[0] = 0.0
        rig.run(60)
        self.assertGreater(rig.game.fired[0], 20)

    def quickly(self, seconds, lag=lambda: 0.0, **about):
        """Farm in real steps with the looks between them. Shots a second, as a share of what the button held down gives."""
        rig = Rig(FakeSalvos, pos=SPOT)
        game, worker = rig.game, rig.worker
        for name, value in about.items():
            setattr(game, name, value)
        game.heat, game.boxes, worker._sleep = game.cool, 999, game.sleep
        worker._make_bag, worker._make_zoom = lambda mem, address: game, lambda pid: mock.Mock(pid=7, status="")
        worker.choose(CANYON, [CANYON])
        worker.farm(Plan())

        def go(until):
            while game.t < until:
                began = game.t
                worker.step()
                game.run(lag())
                worker._pause(began + 0.05)
        go(game.t + 0.3)
        worker.start()
        go(game.t + 40)
        self.assertEqual(worker.status.mode, "farming", worker.status.text)
        before, warm = game.fires, []
        for _ in range(seconds):
            go(game.t + 1)
            warm.append(game.heat)
        self.assertEqual(game.overheated, 0)
        return rig, (game.fires - before) / seconds * game.GAP, min(warm)

    def test_the_button_is_only_down_when_a_shot_may_come(self):
        chance = random.Random(1)
        for what, lag, about, least, cold in (
                ("as recorded", lambda: 0.01, {}, 0.97, 0.9),
                ("slow steps", lambda: 0.03, {}, 0.9, 0.9),
                ("held up at times", lambda: chance.choice((0.01,) * 30 + (0.6,)), {}, 0.9, 0.5),
                ("30 pictures a second", lambda: 0.01, {"FRAME": 1 / 30}, 0.75, 0.25),
                ("144 pictures a second", lambda: 0.01, {"FRAME": 1 / 144}, 0.9, 0.9),
                ("hiccups of the game", lambda: 0.01, {"hiccups": True}, 0.95, 0.9),
                ("presses that are not taken", lambda: 0.01, {"misses": 150}, 0.95, 0.9),
                ("gets hot soon", lambda: 0.01, {"cool": 8.0}, 0.7, 0.25),
                ("one long salvo", lambda: 0.01, {"SIZE": 12}, 0.95, 0.9),
                ("each shot needs the button", lambda: 0.01, {"each": True}, 0.95, 0.9),
                ("single shots", lambda: 0.01, {"SIZE": 1, "GAP": 1.0}, 0.95, 0.9)):
            with self.subTest(what):
                rig, share, warm = self.quickly(60, lag, **about)
                self.assertGreater(share, least)
                self.assertGreater(warm / rig.game.cool, cold)
                self.assertEqual(rig.game.leaves, 0)

    def test_fires_in_bursts_when_the_timer_cannot_be_read(self):
        _, share, _ = self.quickly(100, lambda: 0.01, shut=True)
        self.assertGreater(share, 0.65)                         # 0.69 is all there is

    def test_shots_come_sooner_or_later_than_before(self):
        rig, _, _ = self.quickly(5)
        for gap in (0.1, 0.035, 0.02, 0.1):                     # a skill comes and goes
            rig.game.GAP, before = gap, rig.game.fires
            end = rig.game.t + 20
            while rig.game.t < end:
                rig.worker.step()
                rig.worker._pause(rig.game.t + 0.05)
            self.assertGreater((rig.game.fires - before) / 20 * gap, 0.9 if gap > 0.03 else 0.6, gap)
            self.assertEqual(rig.game.overheated, 0)

    def test_error_between_two_steps(self):
        rig, _, _ = self.quickly(1)
        rig.game.shut = "broken"
        rig.worker._pause(rig.game.t + 0.05)
        self.assertEqual((rig.game.buttons, rig.worker.status.mode), (set(), "idle"))
        self.assertIn("odd", rig.worker.status.game)

    def test_other_window_between_two_steps(self):
        rig, _, _ = self.quickly(1)
        with mock.patch.object(rig.game, "button", side_effect=GameError("not in front")):
            rig.worker._pause(rig.game.t + 0.05)
        self.assertEqual((rig.game.buttons, rig.worker.status.mode), (set(), "farming"))

    def test_each_weapon_gets_its_own_bursts(self):
        for cool in (3.0, 6.0, 12.0, 22.0, 60.0):               # seconds until it overheats; all of them cool in 10 s
            with self.subTest(cool):
                rig = self.rig()
                rig.game.heat = rig.game.cool = cool
                rig.game.boxes = 99
                self.firing(rig)
                rig.run(60)                                     # past what it can fire at first
                rig.game.fired[0] = rig.game.longest = 0.0
                rig.run(200)
                self.assertEqual(rig.game.overheated, 0)
                self.assertGreater(rig.game.fired[0] / 200, 0.93 * cool / (cool + 10))         # nearly all there is
                self.assertLess(rig.game.longest, 3.5)

    def test_never_near_overheating(self):
        rig = self.rig()
        rig.game.heat, rig.game.boxes = 3.0, 99                 # still hot from before
        self.firing(rig)
        rig.run(20, until=lambda s: "left" in rig.game.buttons)
        self.assertGreater(rig.game.heat, 21)                   # it cooled down first
        least = 22.0
        for _ in range(200):
            rig.run(1)
            least = min(least, rig.game.heat)
        self.assertGreater(least, 6)                            # of 22 s
        for _ in range(20):
            rig.run(1.7)
            rig.game.run(4)                                     # the app is held up, the button may be down
        self.assertEqual(rig.game.overheated, 0)
        self.assertFalse(any("overheated" in what for _, what in rig.worker.log))
        rig.game.heat, rig.game.hot = 0.0, True
        rig.run(1)
        self.assertTrue(any("the left weapon overheated" in what for _, what in rig.worker.log))

    def test_the_game_misses_that_the_button_is_up(self):
        rig = self.rig()
        rig.game.boxes = 99
        self.firing(rig)
        least = 22.0
        for i in range(150):
            if i % 10 == 0:
                rig.game.swallows = 1
            rig.run(1)
            least = min(least, rig.game.heat)
        self.assertGreater(least, 5)
        self.assertEqual(rig.game.overheated, 0)
        self.assertGreater(rig.game.leaves, 8)
        self.assertTrue(any("went on firing the left weapon" in what for _, what in rig.worker.log))
        leaves, rig.game.swallows = rig.game.leaves, 0
        rig.run(60)
        self.assertLessEqual(rig.game.leaves, leaves + 1)       # only when it is needed

    def test_still_firing_is_not_cold(self):
        heat, now, left = farm.Heat(), 0.0, 22.0
        for _ in range(8):                                      # cold from the start
            now += 0.1
            heat.may_fire(Weapon("a", 100, left), now)
        while heat.may_fire(Weapon("a", 100, left), now):
            now, left = now + 0.1, left - 0.1
        for _ in range(40):                                     # let go, but the game goes on
            now, left = now + 0.1, left - 0.1
            self.assertFalse(heat.may_fire(Weapon("a", 100, left), now))

    def test_the_player_fires_a_weapon_that_is_not_ours(self):
        heat = farm.Heat()
        self.assertFalse(any(heat.clings(Weapon("a", 100 - i), False, i / 10) for i in range(50)))

    def test_targets_that_are_not_hurt(self):
        rig = self.rig()
        rig.game.mobs = [[900.0, 1000], [1050.0, 1000]]
        self.firing(rig)
        rig.run(60)
        self.assertEqual(rig.game.pressed.count(SHIFT), 0)      # a rest of the weapon is no reason either
        self.assertGreater(rig.game.killed, 20)
        rig.game.mobs[:] = [[2500.0, 1000], [700.0, 1000]]
        rig.game.locked = 0                                     # it went away
        s = rig.run(8)
        self.assertEqual((rig.game.pressed.count(SHIFT), rig.game.locked), (1, 1))
        rig.game.mobs[:] = [[2500.0, 1000], [3000.0, 1000]]
        s = rig.run(50)
        self.assertNotIn("No mob is hurt", s.text)
        self.assertTrue(15 <= rig.game.pressed.count(SHIFT) <= 75, rig.game.pressed.count(SHIFT))
        s = rig.run(60)
        self.assertEqual(s.mode, "farming")
        self.assertIn("No mob is hurt here", s.text)
        self.assertEqual(rig.game.overheated, 0)
        rig.game.mobs[1][0] = 500.0
        killed = rig.game.killed
        s = rig.run(15)
        self.assertGreater(rig.game.killed, killed + 5)
        self.assertNotIn("No mob is hurt", s.text)

    def test_mobs_that_die_from_one_shot(self):
        rig = self.rig()
        rig.game.mobs, rig.game.hurt = [[900.0, 1000], [2100.0, 1000]], 5000
        rig.game.boxes = 99
        self.firing(rig)
        rig.game.killed = 0
        s = rig.run(100)
        self.assertGreater(rig.game.killed, 100)
        self.assertEqual(rig.game.pressed.count(SHIFT), 0)
        self.assertNotIn("No mob is hurt", s.text)
        self.assertRegex(s.text, r"Firing\. \d+ mobs killed\.")

    def test_learns_what_is_too_far(self):
        rig = self.rig()
        rig.game.mobs = [[900.0, 1000]]
        self.firing(rig)
        rig.run(10)
        rig.game.mobs[:] = [[900.0, 1000]] + [[2500.0 + 50 * i, 1000] for i in range(12)]
        rig.game.locked = 1
        rig.run(20, until=lambda s: rig.game.locked == 0)
        self.assertEqual(rig.game.locked, 0)
        self.assertLess(rig.worker._job.missed + 1, 12)         # not two seconds of firing for each of the 12
        rig.game.mobs[:] = [[2100.0, 1000]]                     # farther than any before, but not too far
        rig.game.locked, rig.game.killed = None, 0
        rig.run(20)
        self.assertGreater(rig.game.killed, 5)

    def test_strong_mob(self):
        rig = self.rig()
        rig.game.mobs, rig.game.hurt = [[900.0, 1_000_000], [1000.0, 1000]], 1
        self.firing(rig)
        rig.run(60)
        self.assertEqual((rig.game.pressed.count(SHIFT), rig.game.locked), (0, 0))      # it loses little, but it does

    def test_only_the_right_button_fires(self):
        rig = self.rig(Plan(fire=(NOTHING, WORN)))
        rig.game.mobs = [[2500.0, 1000], [2600.0, 1000]]
        self.firing(rig)
        rig.run(10)
        self.assertGreater(rig.game.pressed.count(SHIFT), 2)

    def test_off_means_hands_off(self):
        rig = self.rig(plan=None)
        s = rig.run(10)
        self.assertEqual((s.mode, s.text, rig.game.pressed, rig.game.buttons),
                         ("idle", "You are at your spot. Hunt as you like.", [], set()))

    def test_ammo_boxes(self):
        rig = self.rig()
        self.firing(rig)
        rig.game.shots = [890, 3000]
        rig.run(2)
        self.assertEqual((rig.game.used.count(BOX), rig.game.boxes), (1, 2))
        self.assertGreater(rig.game.shots[0], 5000)
        rig.game.boxes = 0
        rig.run(3)
        rig.game.shots = [80, 80]
        s = rig.run(3)
        self.assertIn("No ammo box is left.", s.text)
        self.assertEqual((rig.game.used.count(BOX), rig.game.buttons), (1, set()))      # nothing to fire

    def test_only_what_was_chosen(self):
        rig = self.rig(Plan(500_000, (WORN, NOTHING), (SIEGE,)))
        self.firing(rig)
        rig.game.shots, rig.game.hp = [50, 0], 200.0
        rig.run(10)
        self.assertEqual((set(rig.game.used), rig.game.buttons), ({SIEGE}, set()))
        self.assertEqual(rig.zoom.hold.call_args.args[0].distance, 500_000)

    def test_pet(self):
        rig = self.rig()
        rig.game.pet = {PET_SUPPLIES}
        self.firing(rig)
        rig.run(20)
        self.assertEqual((rig.game.pet, rig.game.used.count(PET_SKILLS), rig.game.used.count(PET_SUPPLIES)), (set(PET), 1, 0))
        rig.game.pet = set()                                    # it ran out, or the player switched it off
        rig.run(20)
        self.assertEqual((rig.game.pet, rig.game.used.count(PET_SKILLS), rig.game.used.count(PET_SUPPLIES)), (set(PET), 2, 1))
        rig.game.pet, rig.game.pet_works = {PET_SUPPLIES}, False
        s = rig.run(40)
        self.assertEqual(rig.game.used.count(PET_SKILLS), 5)
        self.assertIn("Firing", s.text)
        self.assertIn("The pet's auto skills do not come on.", s.text)

    def test_pet_that_cannot_be_read_or_was_not_chosen(self):
        for pet, use in ((None, (SIEGE, *PET)), (set(), (SIEGE,))):
            rig = self.rig(Plan(use=use))
            rig.game.pet = pet
            self.firing(rig)
            rig.run(20)
            self.assertEqual(rig.game.used, [SIEGE])            # a press could switch it off

    def test_puts_the_chosen_weapon_on(self):
        for uid, name in ((BIG, "Tamuz Big Smash"), (SAME, "Tamuz Big Smash")):
            rig = self.rig(Plan(fire=(uid, RIGHT)))
            s = self.firing(rig)
            left = s.gear.weapons[0]
            self.assertEqual((left.uid, left.name, rig.game.open, rig.game.at), (uid, name, False, (0, 0)))
            self.assertTrue(rig.game.worn_plain)                # no button was down
            self.assertEqual(rig.game.fired_plain, 0)
            rig.run(20)
            self.assertEqual(rig.game.pressed.count(CODES["I"]), 1)
            self.assertGreater(rig.game.fired[0], 5)

    def test_waits_between_presses_of_a_skill_that_does_not_start(self):
        rig = self.rig()
        rig.game.works = False
        rig.run(60, until=lambda s: SIEGE in rig.game.used)
        rig.run(14)
        self.assertIn(rig.game.used.count(SIEGE), (2, 3, 4))    # each 5 s, not each second

    def test_changes_the_weapon_while_the_skill_is_on(self):
        rig = self.rig()
        self.firing(rig)
        rig.press("stop")
        self.assertIn(SIEGE, rig.game.using)
        rig.worker.farm(Plan(fire=(BIG, WORN)))
        rig.worker.start()
        rig.run(30, until=lambda s: s.gear.weapons[0].uid == BIG)
        self.assertEqual((rig.game.used.count(SIEGE), SIEGE in rig.game.using), (2, False))     # the bag needs that
        self.firing(rig)
        rig.run(10)
        self.assertEqual((rig.game.used.count(SIEGE), SIEGE in rig.game.using), (3, True))
        self.assertEqual(rig.game.pressed.count(KEY_C), 1)      # stayed on the ground

    def test_skill_that_stays_on_when_the_weapon_is_to_be_changed(self):
        rig = self.rig()
        self.firing(rig)
        rig.press("stop")
        rig.worker.farm(Plan(fire=(BIG, WORN)))
        rig.game.works = False
        rig.worker.start()
        s = rig.run(60, until=lambda s: s.good is False)
        self.assertEqual((s.mode, rig.game.open, rig.game.used.count(SIEGE)), ("idle", False, 4))
        self.assertIn("Switch it off", s.text)

    def away(self, **game):
        """It farmed somewhere, and is now to go to a spot elsewhere, still on the ground."""
        rig = self.rig(**game)
        self.firing(rig)
        rig.press("stop")
        rig.worker.choose(STRAIGHT_ON, [STRAIGHT_ON])
        rig.worker.start()
        return rig

    def test_takes_off_with_the_skill_on(self):
        slots = [0] * 50
        slots[23] = SIEGE                                       # on the third page
        for game in ({}, {"slots": slots}):
            rig = self.away(**game)
            rig.game.page = 0
            s = rig.run(20, until=lambda s: s.mode == "flying")
            self.assertEqual((s.mode, SIEGE in rig.game.using, rig.game.used.count(SIEGE)), ("flying", False, 2))
            self.firing(rig, 90)
            self.assertLess(math.dist(rig.game.pos[::2], STRAIGHT_ON.points[-1][::2]), 600)

    def test_does_not_take_off(self):
        for broken, text in (("works", "Switch it off"), ("lifts", "does not take off")):
            rig = self.away()
            setattr(rig.game, broken, False)
            s = rig.run(60, until=lambda s: s.good is False)
            self.assertEqual((s.mode, s.watching, s.going_back), ("idle", False, False))
            self.assertIn(text, s.text)

    def rich(self, portals=3, store=True, **about):
        """Farming, and now the bag gets nearly full of SPI."""
        rig = self.rig(start=False)
        rig.game.cards, rig.game.portals = 2, portals
        rig.worker.plan(3, True, False, store)
        rig.worker._make_shops = rig.worker._make_camera = mock.Mock()
        for name, value in about.items():
            setattr(rig.game, name, value)
        rig.run(3)
        rig.worker.start()
        self.firing(rig)
        rig.run(20)
        self.assertEqual(rig.worker.status.mode, "farming")
        rig.game.money = 1_900_000_000
        return rig

    def notes(self, rig):
        return [what for _, what in rig.worker.log]

    def test_leaves_with_a_portal_when_the_bag_is_nearly_full(self):
        rig = self.rich()
        s = rig.run(40, until=lambda s: s.mode == "city")
        self.assertEqual((s.mode, rig.game.portals, rig.game.buttons), ("city", 2, set()), self.notes(rig))
        self.assertIsNotNone(rig.worker._job.store)
        self.assertEqual(rig.game.killed, 0)

    def test_stays_when_there_is_no_way(self):
        for about, text in (({"portals": 0}, "no portal item"), ({"leads": False}, "did not lead to the city")):
            rig = self.rich(**about)
            rig.run(90, until=lambda s: any(text in n for n in self.notes(rig)))
            self.assertTrue([n for n in self.notes(rig) if text in n], self.notes(rig))
            self.firing(rig)                                    # goes on
            left = rig.game.portals
            rig.run(60)
            self.assertEqual((rig.worker.status.mode, rig.game.portals), ("farming", left))     # and does not try again soon
            self.assertTrue(rig.worker.status.watching)

    def test_stays_when_it_is_not_wanted(self):
        rig = self.rich(store=False)
        rig.run(30)
        self.assertEqual((rig.worker.status.mode, rig.game.portals), ("farming", 3))

    def test_dies_or_stops_on_the_way_to_the_city(self):
        rig = self.rich()
        rig.run(40, until=lambda s: s.mode == "leaving")
        self.assertEqual(rig.press("stop").mode, "idle")
        rig.run(20)
        self.assertEqual((rig.game.map, rig.worker.status.watching), (3003, False))
        rig = self.rich()
        rig.run(40, until=lambda s: s.mode == "leaving")
        rig.game.hp = 0
        s = rig.run(5)
        self.assertEqual(s.mode, "respawning")
        rig.run(200, until=lambda s: s.mode == "farming")
        s = rig.run(120, until=lambda s: s.mode == "city")      # then it goes
        self.assertEqual(s.mode, "city", self.notes(rig))

    def test_weapon_that_cannot_be_put_on(self):
        rig = self.rig(Plan(fire=(BIG, WORN)))
        rig.game.wear_works = False
        s = rig.run(120, until=lambda s: s.good is False)
        self.assertEqual((s.mode, s.watching, rig.game.open, rig.game.buttons), ("idle", False, False, set()))
        self.assertIn("could not be put on", s.text)

    def test_weapon_that_is_gone(self):
        for fire in ((999, WORN), (WORN, BIG)):                 # the second is one for the other button
            rig = self.rig(Plan(fire=fire), at=CANYON.points[0])
            s = rig.run(1)
            self.assertEqual((s.mode, s.watching, s.good, rig.game.pressed), ("idle", False, False, []))
            self.assertIn("is not in your bag any more", s.text)

    def test_other_window_while_changing_the_weapon(self):
        rig = self.rig(Plan(fire=(BIG, WORN)))
        rig.run(30, until=lambda s: s.text == "Changing the weapon." and rig.game.open)
        rig.game.front = False
        self.assertEqual(rig.run(2).text, "Click into the game.")
        rig.game.front = True
        self.assertEqual(self.firing(rig).gear.weapons[0].uid, BIG)

    def test_slots_on_another_page(self):
        slots = [0] * 50                                        # not even the pet
        slots[23], slots[24], slots[5] = SIEGE, SHIELD, BOX
        rig = self.rig(slots=slots)
        self.firing(rig)
        self.assertEqual(rig.game.pressed.count(TAB), 2)
        rig.run(1)
        self.assertEqual(rig.game.used, [SIEGE, SHIELD])
        rig.game.shots = [10, 10]
        rig.run(5)
        self.assertEqual((rig.game.used[-1], rig.game.page), (BOX, 0))

    def test_siege_skill_on_no_slot(self):
        rig = self.rig(slots=(0,) * 50)
        s = rig.run(1)
        self.assertEqual((s.mode, s.watching, s.good, rig.game.pressed), ("idle", False, False, []))
        self.assertIn("Put Tấn Công Toàn Diện on a quick slot", s.text)

    def test_siege_skill_ends(self):
        rig = self.rig()
        self.firing(rig)
        rig.run(3)
        rig.game.using.pop(SIEGE)
        rig.run(4)
        self.assertEqual((rig.game.used.count(SIEGE), SIEGE in rig.game.using), (2, True))
        self.assertIn("right", rig.game.buttons)

    def test_siege_skill_that_is_never_shown(self):
        rig = self.rig()
        rig.game.hidden = True
        s = rig.run(60, until=lambda s: "Firing" in s.text)
        self.assertIn("Firing", s.text)
        rig.run(30)
        self.assertEqual((rig.game.used.count(SIEGE), SIEGE in rig.game.using), (3, True))

    def test_siege_skill_that_does_not_work_at_first(self):
        rig = self.rig()
        self.firing(rig)
        rig.game.works = False
        rig.run(3)
        rig.game.using.pop(SIEGE)
        s = rig.run(30)
        self.assertEqual((s.mode, rig.game.buttons), ("farming", set()))
        rig.game.works = True
        self.firing(rig, 10)

    def test_no_ground_to_land_on(self):
        rig = self.rig()
        rig.game.can_land = False
        s = rig.run(200, until=lambda s: s.good is False)
        self.assertIn("did not land", s.text)
        self.assertEqual((s.watching, rig.game.pressed.count(KEY_C), rig.game.down, rig.game.at),
                         (False, 12, set(), (0, 0)))
        self.assertLess(math.dist(rig.game.pos, SPOT), 500)     # it circled meanwhile

    def test_comes_down_first(self):
        for high in (640.0, 1200.0, 1700.0):                    # the game lands from less than 180 m above the ground, at 400
            with self.subTest(high):
                rig = self.rig(at=(SPOT[0], high, SPOT[2]))
                self.firing(rig, 120)
                self.assertLess(math.dist(rig.game.pos[::2], SPOT[::2]), 600)
                self.assertLessEqual(rig.game.pressed.count(KEY_C), 2 + (high - 580) / 100)

    def test_thrown_off_the_ground(self):
        rig = self.rig()
        self.firing(rig)
        rig.game.phase, rig.game.using, rig.game.pos = 0, {}, (rig.game.pos[0], 450.0, rig.game.pos[2])
        rig.run(1)
        self.assertEqual(rig.game.buttons, set())
        self.firing(rig)

    def test_started_on_the_ground_away_from_the_spot(self):
        rig = self.rig(at=(CANYON.points[0][0], 400.0, CANYON.points[0][2]), start=False)
        rig.game.phase = LANDED
        rig.worker.start()
        s = rig.run(5, until=lambda s: s.mode == "flying")
        self.assertEqual((s.mode, rig.game.pressed.count(KEY_C), rig.game.phase), ("flying", 1, 0))
        rig = self.rig(at=(CANYON.points[0][0], 400.0, CANYON.points[0][2]), start=False)
        rig.game.phase = LANDED
        rig.game.tap = rig.game.pressed.append                  # C does nothing
        rig.worker.start()
        s = rig.run(20)
        self.assertEqual((s.mode, s.good, rig.game.pressed.count(KEY_C)), ("idle", False, 5))

    def test_dies_comes_back_and_goes_on(self):
        rig = self.rig()
        self.firing(rig)
        rig.game.hp = 0.0
        s = rig.run(0.2)
        self.assertEqual((s.mode, s.returns, rig.game.buttons), ("respawning", 1, set()))
        rig.run(120, until=lambda s: s.mode == "flying")
        self.firing(rig, 120)
        rig.run(310)
        rig.game.hp = 0.0
        self.assertEqual(rig.run(0.2).returns, 1)               # it had hunted long enough

    def test_other_window_in_front(self):
        rig = self.rig()
        self.firing(rig)
        rig.game.front = False
        s = rig.run(5)
        self.assertEqual((s.mode, s.text, rig.game.buttons, rig.game.beeps), ("farming", "Click into the game.", set(), 1))
        rig.game.front = True
        self.firing(rig, 2)

    def test_ship_gone_for_a_moment(self):
        rig = self.rig()
        self.firing(rig)
        rig.gone = True
        rig.run(1)
        self.assertEqual((rig.worker.status.mode, rig.game.buttons), ("idle", set()))
        rig.gone = False
        self.firing(rig, 10)

    def test_gear_that_cannot_be_read(self):
        rig = self.rig()
        self.firing(rig)
        rig.game.unread = True
        rig.run(1)
        self.assertEqual((rig.worker.status.mode, rig.game.buttons), ("farming", set()))
        rig.game.unread = False
        self.firing(rig, 5)
        rig.game.unread = True
        s = rig.run(20)
        self.assertEqual((s.mode, s.watching, s.good), ("idle", False, False))

    def test_another_map(self):
        rig = self.rig()
        self.firing(rig)
        rig.game.map = 3004
        s = rig.run(0.2)
        self.assertEqual((s.mode, s.watching, rig.game.buttons), ("idle", False, set()))
        self.assertIn("map 3004", s.text)

    def test_pushed_to_the_city(self):
        rig = self.rig()
        self.firing(rig)
        rig.game.map = 1051
        s = rig.run(0.2)
        self.assertEqual((s.mode, s.watching, rig.game.buttons), ("idle", False, set()))
        self.assertIn("in the city", s.text)


class ReaderTest(unittest.TestCase):
    def client(self):
        mem = City()
        for i, name in enumerate((farm.SKILLS, farm.WEAPON, farm.SLOTS, farm.ICONS, farm.MOB)):
            mem.vt[name] = mem._class(name, 0x9000 + 0x400 * i)
        ship, main = mem.room(0x2000), mem.slots[MAIN_SLOT]
        self.assertEqual(mem.read(main, 8), struct.pack("<Q", mem.vt[MAIN]))
        mem.weapons = []
        for at, name, count in zip(farm.SHIP_WEAPONS, ("Rantea [Lv10]", "Arien"), (6000, 5700)):
            weapon, item, info = mem.object(farm.WEAPON, 160), mem.room(128), mem.room(128)
            mem.put(ship + at, "<Q", weapon)
            mem.put(weapon + 80, "<Q", item)
            mem.put(weapon + 104, "<d", 22.0 if count == 6000 else 0)
            mem.put(item + 16, "<Q", 7_000_000_000 + count)
            mem.put(item + 32, "<Q", info)
            mem.put(item + 64, "<i", count)
            mem.put(info + 9, "20s", name.encode())
            mem.weapons.append(weapon)
        mem.skills, one, other = mem.object(farm.SKILLS, 128), mem.room(128), mem.room(128)
        mem.one, mem.other = one, other
        mem.put(ship + farm.SHIP_SKILLS, "<Q", mem.skills)
        mem.put(one + 24, "<I", SIEGE + 9)
        mem.put(one + 120, "<iB", 4, 1)
        mem.put(other + 24, "<I", SHIELD + 1)
        mem.put(other + 120, "<iB", 5, 0)
        head, left, right = (mem.room(64) for _ in range(3))
        mem.put(head, "<3QH", left, left, right, 0x101)
        mem.put(left, "<3QHxxxxxxQQ", head, head, right, 1, 5, one)
        mem.put(right, "<3QHxxxxxxQQ", head, left, head, 1, 6, other)
        mem.put(mem.skills + 8, "<2Q", head, 2)
        mem.put(ship + 3794, "<B", 1)
        mem.quick = mem.object(farm.SLOTS, 4200)
        mem.put(main + 360, "<Q", mem.quick)
        mem.put(mem.quick + 88 + 80 * 11, "<I", SIEGE)
        mem.put(mem.quick + 88 + 80 * 31, "<I", SIEGE)
        mem.put(mem.quick + 4172, "<i", 2)
        mem.icons, mem.list = mem.object(farm.ICONS, 256), mem.room(64)
        mem.put(main + 456, "<Q", mem.icons)
        for i, number in enumerate((8000010, PET_SKILLS)):
            icon = mem.room(32)
            mem.put(icon + 8, "<I", number)
            mem.put(mem.list + 8 * i, "<Q", icon)
        mem.put(mem.icons + 88, "<3Q", mem.list, mem.list + 16, mem.list + 32)
        mem.ship = ship
        return mem

    def test_sockets_of_the_pet(self):
        mem = self.client()
        reader = GearReader(mem, mem.ship)
        self.assertEqual(reader.read().pet, {PET_SKILLS})
        mem.put(mem.icons + 88, "<2Q", mem.list, mem.list + 8)
        self.assertEqual(reader.read().pet, set())
        mem.put(mem.icons + 88, "<2Q", 0, 0)
        self.assertEqual(reader.read().pet, set())
        mem.put(mem.icons + 88, "<2Q", mem.list, mem.list + 3)
        self.assertIsNone(reader.read().pet)                    # not known, so its keys are left alone

    def test_locked_mob(self):
        mem = self.client()
        reader = GearReader(mem, mem.ship)
        self.assertIsNone(reader.read().target)
        mob = mem.object(farm.MOB, 3200)
        mem.put(mem.ship + 3768, "<Q", mob)
        mem.put(mob + 3172, "<i", 1018)
        here = struct.unpack("<3f", mem.read(mem.ship + 48, 12))
        mem.put(mob + 48, "<3f", here[0] + 300, here[1], here[2] - 400)
        target = reader.read().target
        self.assertEqual(target[:2], (mob, 1018))
        self.assertAlmostEqual(target.far, 500, places=1)
        other = mem.object(farm.MOB, 3200)
        mem.put(other + 3172, "<i", 300)
        mem.put(mem.ship + 3768, "<Q", other)
        self.assertEqual(reader.read().kills, 0)                # it let go of a living one
        mem.put(mem.ship + 3768, "<Q", mob)
        reader.read()
        mem.put(mob + 3172, "<i", 0)
        mem.put(mem.ship + 3768, "<Q", other)                   # the game is at the next one already
        self.assertEqual([reader.read().kills for _ in range(3)], [1, 1, 1])
        mem.put(other + 3172, "<i", -5)
        self.assertEqual([reader.read().kills for _ in range(3)], [2, 2, 2])    # dead, but still locked
        mem.put(mem.ship + 3768, "<Q", mem.skills)              # something else, as another player would be
        self.assertIsNone(reader.read().target)

    def test_reads_it(self):
        mem = self.client()
        gear = GearReader(mem, mem.ship).read()
        self.assertEqual(gear.weapons, (("Rantea [Lv10]", 6000, 22, 7_000_006_000), ("Arien", 5700, 0, 7_000_005_700)))
        self.assertEqual((gear.using, gear.cooling, gear.on_ground, gear.page), ({SIEGE}, {SHIELD}, False, 2))
        self.assertEqual((gear.place(SIEGE), gear.key(SIEGE), gear.key(BOX)), ((3, 1), "2, page 4", ""))
        self.assertEqual(gear._replace(page=0).place(SIEGE), (1, 1))
        mem.put(mem.ship + farm.SHIP_WEAPONS[1], "<Q", 0)
        mem.put(mem.one + 120, "<iB", 5, 0)
        mem.put(mem.other + 120, "<iB", 6, 0)
        mem.put(mem.ship + 3794, "<B", 0)
        gear = GearReader(mem, mem.ship).read()
        self.assertEqual((gear.weapons[1], gear.using, gear.cooling, gear.on_ground), (None, set(), set(), True))

    def test_timer(self):
        mem = self.client()
        reader = GearReader(mem, mem.ship)
        mem.put(mem.weapons[0] + 112, "<d", 0.035)
        self.assertEqual(reader.timer(0), 0.035)
        mem.put(mem.weapons[0] + 112, "<d", -7)
        self.assertIsNone(reader.timer(0))
        mem.put(mem.ship + farm.SHIP_WEAPONS[0], "<Q", 0)
        self.assertIsNone(reader.timer(0))

    def test_another_layout_is_refused(self):
        for at, value, what in ((farm.SHIP_SKILLS, "weapons", "CSkill "), (farm.SHIP_WEAPONS[0], "skills", "CWeaponItemInfo")):
            mem = self.client()
            other = mem.weapons[0] if value == "weapons" else mem.skills
            mem.put(mem.ship + at, "<Q", other)
            with self.assertRaisesRegex(GameError, what):
                GearReader(mem, mem.ship)
        mem = self.client()
        mem.put(mem.quick + 4172, "<i", 77)
        with self.assertRaises(GameError):
            GearReader(mem, mem.ship)


if __name__ == "__main__":
    unittest.main()
