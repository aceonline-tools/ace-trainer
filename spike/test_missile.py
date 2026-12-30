"""python -m unittest spike/test_missile.py   (from the AceTrainer folder)"""
import math
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import missile
from acetrainer import game
from acetrainer.pilot import unit
from tests.test_game import BASE, HEAP, ID_AT, SHIP, FakeMemory

ROOT, SCENE, POOL, MONSTER = 0x9000, 0x9400, 0xA000, 0x8F00
COUNT, WARN = 0x5F08, 0x5F00


class World(FakeMemory):
    """A ship flying straight, and missiles that chase it the way ao-4.6 does it. Only its bytes are visible."""

    def __init__(self, shots, in_scene=True, seconds=20.0, links=(missile.NEXT, missile.CHILD), target=56):
        super().__init__(game.SHIP_SLOT)
        self.t, self.shots, self.seconds = 0.0, list(shots), seconds
        self.next, self.child, self.target = *links, target
        self.pos, self.life, self.live = [5000.0, 800.0, 5000.0], 7000.0, []
        self.vt = {n: self._class(n, 0x5000 + 0x400 * i) for i, n in enumerate(
            (b"CWeapon", b"CSceneData", b"CWeaponMissileData", b"CWeaponRocketData", b"CWeaponFastData", b"CMonsterData"))}
        self._q(MONSTER, self.vt[b"CMonsterData"])
        self._q(SCENE, self.vt[b"CSceneData"])
        self._q(ROOT, self.vt[b"CWeapon"])
        self._q(ROOT + 8, HEAP + SCENE)
        if in_scene:
            self._q(SCENE + 0x188, HEAP + ROOT)
            struct.pack_into("<Q", self.image, missile.SCENE_SLOT, HEAP + SCENE)
        self.show()

    def _class(self, name, at):
        text = b".?AV" + name + b"@@\0"
        self.image[at:at + len(text)] = text
        struct.pack_into("<6I", self.image, at + 0x100, 1, 0, 0, at - 16, 0, at + 0x100)
        struct.pack_into("<Q", self.image, at + 0x200, BASE + at + 0x100)
        return BASE + at + 0x208

    def _q(self, at, value):
        struct.pack_into("<Q", self.heap, at, value)

    def sleep(self, seconds):
        self.t += seconds
        self.pos[2] -= 288 * seconds
        for shot in [s for s in self.shots if s["at"] <= self.t]:
            self.shots.remove(shot)
            used = {m["slot"] for m in self.live}
            self.live.insert(0, {"kind": b"CWeaponMissileData", "speed": 500.0, "homing": True, "own": False, **shot,
                                 "pos": [a + b for a, b in zip(self.pos, shot["off"])], "target": True, "gone": None,
                                 "slot": min(set(range(12)) - used), "head": (0, 0, -1)})
        for m in self.live[:]:
            if m["target"] and m["homing"]:
                m["head"] = unit([a - b for a, b in zip(self.pos, m["pos"])])
            m["pos"] = [p + h * m["speed"] * seconds for p, h in zip(m["pos"], m["head"])]
            if m["gone"] is None and not m["own"] and math.dist(m["pos"], self.pos) < missile.HIT_AT:
                m["target"], m["gone"] = False, self.t + 0.5
                self.life -= m.get("damage", 300)
            if m["gone"] and self.t > m["gone"]:
                self.live.remove(m)
        self.show()

    def show(self):
        struct.pack_into("<3f", self.heap, SHIP + 48, *self.pos)
        struct.pack_into("<6f", self.heap, SHIP + 72, 0, 1, 0, 0, 0, -1)
        struct.pack_into("<f", self.heap, SHIP + ID_AT + 148, self.life)
        aimed = sum(m["target"] and not m["own"] for m in self.live)
        struct.pack_into("<i", self.heap, SHIP + COUNT, aimed)
        struct.pack_into("<i", self.heap, SHIP + WARN, int(aimed > 0))
        struct.pack_into("<i", self.heap, SHIP + 0x5E00, int(self.t) % 5)       # some other small number
        places = [HEAP + POOL + 0x200 * m["slot"] for m in self.live]
        self._q(ROOT + self.child, places[0] if places else 0)
        for i, (m, place) in enumerate(zip(self.live, places)):
            at = place - HEAP
            self._q(at, self.vt[m["kind"]])
            self._q(at + self.next, places[i + 1] if i + 1 < len(places) else 0)
            ship, monster = HEAP + SHIP, HEAP + MONSTER
            self._q(at + self.target - 8, ship if m["own"] else monster)
            self._q(at + self.target, monster if m["own"] else ship if m["target"] else 0)
            struct.pack_into("<3f", self.heap, at + self.target + 8, *m["pos"])
            struct.pack_into("<3f", self.heap, at + self.target + 56, *m["head"])

    # what the script uses
    def stop(self):
        return self.t >= self.seconds

    def go(self):
        study, said, self.saved = missile.Study(), [], []
        how = missile.watch(6165, study, self.stop, lambda ident: (self, game.Ship(self, ident)), lambda: self.t, self.sleep,
                            said.append, save=self.saved.append)
        return study, how, said


BEHIND, ABOVE = (0, 0, 800), (300, 700, 100)


class MissileTest(unittest.TestCase):
    def test_hits(self):
        world = World([{"at": 1, "off": BEHIND}, {"at": 7, "off": BEHIND}, {"at": 7.3, "off": ABOVE}])
        study, how, said = world.go()
        self.assertEqual((how, len(study.done), study.most), ("in the scene", 3, 2))
        first = study.done[0]
        self.assertEqual((first.first_where, study.damage(first)), ("behind", 300.0))
        self.assertAlmostEqual(first.rows[-1][1], missile.HIT_AT, delta=15)
        self.assertGreater(min(first.agree), 0.99)
        self.assertAlmostEqual(sum(first.speeds) / len(first.speeds), 500, delta=15)
        guess = [g for at, g in first.guesses if 0.9 <= first.ended - at <= 1.1][0]
        self.assertAlmostEqual(guess, first.ended, delta=0.15)
        text = study.report(how)
        self.assertIn("target field at: [(56,", text)
        counts, warnings = study.counters()
        self.assertEqual((counts[0][1], warnings[0][1]), (COUNT, WARN))
        self.assertGreater(counts[0][0], 0.95)
        self.assertIn("nearest behind", " ".join(said))
        self.assertNotIn("6165", text)

    def test_a_missile_that_does_nothing_shows_as_no_damage(self):
        study, _, _ = World([{"at": 1, "off": BEHIND, "damage": 0}, {"at": 9, "off": BEHIND}]).go()
        self.assertEqual([study.damage(t) for t in study.done], [0.0, 300.0])

    def test_own_shots_and_bullets_are_not_missiles_at_you(self):
        study, how, said = World([{"at": 1, "off": (0, 0, -50), "own": True, "homing": False},
                                  {"at": 2, "off": BEHIND, "kind": b"CWeaponFastData", "speed": 3000.0}]).go()
        self.assertEqual((study.own, study.most), (1, 0))
        self.assertIn("'WeaponFastData': 1", study.report(how))
        self.assertFalse([s for s in said if "missile," in s])

    def test_another_layout_is_worked_out(self):
        world = World([{"at": 1, "off": BEHIND}, {"at": 1.5, "off": ABOVE}, {"at": 6, "off": BEHIND}],
                      links=(32, 8), target=72)
        study, _, said = world.go()
        self.assertEqual((len(study.done), study.most), (3, 2))
        self.assertAlmostEqual(study.done[-1].rows[-1][1], missile.HIT_AT, delta=15)
        self.assertIn("target field used: 72", world.saved[-1])
        self.assertIn("followed all", world.saved[-1])

    def test_says_what_it_sees_and_saves_while_running(self):
        world = World([{"at": 5, "off": (0, 0, -50), "own": True, "homing": False}])
        _, _, said = world.go()
        self.assertTrue(any("Shots in the game now: none" in s for s in said))
        self.assertTrue(any("1 WeaponMissileData. Aimed at you: 0" in s for s in said))
        self.assertGreaterEqual(len(world.saved), 4)
        self.assertIn("raw entries: ship at 20000100", world.saved[-1])
        self.assertIn("root ", world.saved[-1])

    def test_list_found_by_searching(self):
        study, how, _ = World([{"at": 1, "off": BEHIND}], in_scene=False).go()
        self.assertEqual((how, len(study.done)), ("by searching", 1))

    def test_no_list_or_no_missiles_still_reports(self):
        world = World([], seconds=3)
        world._q(ROOT, 0)
        study, how, said = world.go()
        self.assertIn("list found: no", study.report(how))
        self.assertTrue(any("not found" in s for s in said))
        study, how, _ = World([], seconds=3).go()
        self.assertIn("counter: not found", study.report(how))

    def test_map_change_connects_again(self):
        world = World([{"at": 6, "off": BEHIND}])
        real, connects = world.sleep, []

        def sleep(seconds):
            real(seconds)
            if 2 < world.t < 2.5:
                struct.pack_into("<I", world.heap, SHIP + ID_AT, 0)
            else:
                struct.pack_into("<I", world.heap, SHIP + ID_AT, 6165)
        world.sleep = sleep
        study, _, said = world.go()
        self.assertEqual(sum("Connected" in s for s in said), 2, connects)
        self.assertEqual(len(study.done), 1)

    def test_long_run_stays_small_and_quick(self):
        import os
        import time
        study, began = missile.Study(), time.perf_counter()
        for _ in range(400):
            study._look_for_counter(os.urandom(missile.SHIP))       # worse than the real thing: all of it changes
            study.samples += 1
        self.assertLess((time.perf_counter() - began) / 400, missile.STEP / 2)
        self.assertLess(sum(len(c) for c in study.ints.values() if c), 100)

    def test_words(self):
        for side, above, wanted in ((0, 0, "ahead"), (0, 179, "behind"), (90, 0, "right"), (-90, 0, "left"),
                                    (0, 90, "above"), (-100, -100, "behind left below"), (30, 0, "ahead right")):
            self.assertEqual(missile.words(side, above), wanted)

    def test_never_presses_or_writes(self):
        source = Path(missile.__file__).read_text("utf-8")
        for word in ("SendInput", "SetCursorPos", "keybd_event", "mouse_event", "WriteProcessMemory", "SetWindowsHook"):
            self.assertNotIn(word, source)


if __name__ == "__main__":
    unittest.main()
