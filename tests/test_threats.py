import math
import random
import struct
import unittest

from acetrainer import game, threats
from acetrainer.pilot import unit
from acetrainer.threats import Threats, where
from tests.test_game import BASE, HEAP, SHIP, FakeMemory

LIST, SCENE, POOL, MONSTER = 0x9000, 0x9400, 0xA000, 0x8F00
MISSILE, BULLET = b"CWeaponMissileData", b"CWeaponFastData"
BEHIND = (0, 0, 800)


class Sky(FakeMemory):
    """A ship flying straight at 288 m/s, and shots around it. Only their bytes are visible."""

    def __init__(self):
        super().__init__(game.SHIP_SLOT)
        self.t, self.pos, self.shots = 0.0, [5000.0, 800.0, 5000.0], []
        self.vt = {n: self._class(n, 0x5000 + 0x400 * i) for i, n in enumerate(
            (b"CWeapon", b"CSceneData", MISSILE, b"CWeaponRocketData", BULLET, b"CMonsterData"))}
        self._q(SCENE, self.vt[b"CSceneData"])
        self._q(SCENE + 0x188, HEAP + LIST)
        self._q(LIST, self.vt[b"CWeapon"])
        struct.pack_into("<Q", self.image, threats.SCENE_SLOT, HEAP + SCENE)
        self.show()

    def _class(self, name, at):
        text = b".?AV" + name + b"@@\0"
        self.image[at:at + len(text)] = text
        struct.pack_into("<6I", self.image, at + 0x100, 1, 0, 0, at - 16, 0, at + 0x100)
        struct.pack_into("<Q", self.image, at + 0x200, BASE + at + 0x100)
        return BASE + at + 0x208

    def _q(self, at, value):
        struct.pack_into("<Q", self.heap, at, value)

    def fire(self, off, kind=MISSILE, speed=500.0, target=HEAP + SHIP, nose=None):
        shot = {"pos": [a + b for a, b in zip(self.pos, off)], "kind": kind, "speed": speed, "target": target,
                "nose": nose, "homing": nose is None}
        self.shots.append(shot)
        return shot

    def run(self, seconds):
        for _ in range(max(1, round(seconds / 0.01))):
            self.t += 0.01
            self.pos[2] -= 2.88
            for s in self.shots:
                if s["homing"]:
                    s["nose"] = unit([a - b for a, b in zip(self.pos, s["pos"])])
                s["pos"] = [p + n * s["speed"] * 0.01 for p, n in zip(s["pos"], s["nose"])]
        self.show()

    def show(self):
        struct.pack_into("<3f", self.heap, SHIP + 48, *self.pos)
        struct.pack_into("<6f", self.heap, SHIP + 72, 0, 1, 0, 0, 0, -1)
        self._q(LIST + threats.CHILD, HEAP + POOL if self.shots else 0)
        for i, s in enumerate(self.shots):
            at = POOL + 0x200 * i
            self._q(at, self.vt[s["kind"]])
            self._q(at + threats.NEXT, HEAP + at + 0x200 if i + 1 < len(self.shots) else 0)
            self._q(at + threats.TARGET - 8, HEAP + MONSTER)
            self._q(at + threats.TARGET, s["target"])
            struct.pack_into("<3f", self.heap, at + threats.POS, *s["pos"])
            struct.pack_into("<3f", self.heap, at + threats.NOSE, *(s["nose"] or (0, 0, -1)))

    def look(self, reader, seconds=0.05):
        self.run(seconds)
        return reader.read(self.ship.read(), self.t)

    def reader(self):
        self.ship = game.Ship(self, 6165)
        return Threats(self, self.ship.address)


class ThreatsTest(unittest.TestCase):
    def test_a_missile_from_behind_all_the_way(self):
        sky, seen = Sky(), []
        reader, shot = sky.reader(), sky.fire(BEHIND)
        while math.dist(shot["pos"], sky.pos) > threats.HIT_AT:
            seen.append((sky.t + 0.05, *sky.look(reader)))
        self.assertEqual({m.where for _, m in seen}, {"behind"})
        self.assertAlmostEqual(seen[0][1].away, 789, delta=3)
        self.assertIsNone(seen[0][1].seconds)               # its speed is not known yet
        for t, m in seen[5:]:
            self.assertAlmostEqual(t + m.seconds, sky.t, delta=0.15)

    def test_from_every_side(self):
        for off in ((0, 900, 0), (0, 0, -900), (-700, 200, -300), (500, -100, 700)):
            with self.subTest(off):
                sky, guesses = Sky(), []
                reader, shot = sky.reader(), sky.fire(off)
                while math.dist(shot["pos"], sky.pos) > threats.HIT_AT:
                    guesses += [sky.t + m.seconds for m in sky.look(reader) if m.seconds is not None]
                self.assertGreater(len(guesses), 10)
                self.assertLess(max(abs(g - sky.t) for g in guesses), 0.3)

    def test_a_ship_as_fast_as_the_missile(self):
        self.assertIsNone(threats.time_to_hit(500, 1.0, 465, 465))          # running away from it
        self.assertAlmostEqual(threats.time_to_hit(960, -1.0, 465, 465), 1.0)       # flying into it

    def test_busy_pc(self):
        sky, r = Sky(), random.Random(3)
        reader, shot, guesses = sky.reader(), sky.fire(BEHIND), []
        while math.dist(shot["pos"], sky.pos) > threats.HIT_AT:
            found = sky.look(reader, r.choice((0.04, 0.05, 0.07, 0.12, 0.3)))
            guesses += [sky.t + m.seconds for m in found if m.seconds is not None]
        self.assertGreater(len(guesses), 10)
        self.assertLess(max(abs(g - sky.t) for g in guesses), 0.35)

    def test_flying_past_has_no_seconds(self):
        sky = Sky()
        reader = sky.reader()
        sky.fire((-300, 0, -100), nose=(0, 0, 1))
        sky.fire((0, 0, 300), nose=(0, 0, 1))
        for _ in range(8):
            found = sky.look(reader)
        self.assertEqual([m.seconds for m in found], [None, None])

    def test_most_urgent_first(self):
        sky = Sky()
        reader = sky.reader()
        sky.fire((0, 0, 100), nose=(0, 0, 1))               # near, but going away
        sky.fire((0, 900, 0))
        sky.fire((0, 0, -900))                              # head-on is the quickest
        for _ in range(8):
            found = sky.look(reader)
        self.assertEqual([m.where for m in found][0], "ahead")
        self.assertEqual([m.seconds is None for m in found], [False, False, True])

    def test_only_missiles_at_the_ship(self):
        sky = Sky()
        reader = sky.reader()
        self.assertEqual(sky.look(reader), ())
        sky.fire(BEHIND, kind=BULLET)
        sky.fire(BEHIND, target=HEAP + MONSTER)
        sky.fire(BEHIND, target=0)
        self.assertEqual(sky.look(reader), ())
        sky.fire(BEHIND, kind=b"CWeaponRocketData")
        self.assertEqual(len(sky.look(reader)), 1)

    def test_who_fired_it(self):
        sky = Sky()
        reader = sky.reader()
        sky.fire(BEHIND)
        m, = sky.look(reader)
        self.assertEqual((m.known, m.by), (False, HEAP + POOL))         # not a monster (any more): the missile itself
        self.assertLess(math.dist(m.at, sky.shots[0]["pos"]), 0.01)
        sky._q(MONSTER, sky.vt[b"CMonsterData"])
        struct.pack_into("<3f", sky.heap, MONSTER + 48, 4000, 700, 5600)
        m, = sky.look(reader)
        self.assertEqual((m.known, m.by, m.at), (True, HEAP + MONSTER, (4000, 700, 5600)))
        struct.pack_into("<f", sky.heap, MONSTER + 48, float("nan"))
        self.assertFalse(sky.look(reader)[0].known)

    def test_an_endless_or_broken_list(self):
        sky = Sky()
        reader = sky.reader()
        sky.fire(BEHIND)
        sky.look(reader)
        for after in (HEAP + POOL, 0x1234567812345678, 3):
            sky._q(POOL + threats.NEXT, after)
            self.assertEqual(len(reader.read(sky.ship.read(), sky.t)), 1)
        struct.pack_into("<f", sky.heap, POOL + threats.POS, float("nan"))
        self.assertEqual(reader.read(sky.ship.read(), sky.t), ())

    def test_list_not_there(self):
        sky = Sky()
        reader = sky.reader()
        sky._q(SCENE + 0x188, 0)
        for look in (lambda: reader.read(sky.ship.read(), sky.t), sky.reader):
            with self.assertRaises(game.GameError):
                look()

    def test_words(self):
        for side, above, wanted in ((0, 0, "ahead"), (0, 179, "behind"), (90, 0, "right"), (-90, 0, "left"),
                                    (0, 90, "above"), (-100, -100, "behind left below"), (30, 0, "ahead right")):
            self.assertEqual(where(side, above), wanted)
