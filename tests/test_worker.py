import math
import time
import unittest
from unittest import mock

from acetrainer.flight import KEY_S
from acetrainer.game import AntiCheatActive, GameError
from acetrainer.respawn import pick_route
from acetrainer.route import Route
from acetrainer.threats import Missile
from acetrainer.worker import Worker
from tests.fake import FakeGame
from tests.test_flight import CANYON, SPOT


class Memory:
    pid, closed = 7, 0

    def close(self):
        self.closed += 1


class Threats:
    missiles = ()

    def read(self, state, now):
        if isinstance(self.missiles, Exception):
            raise self.missiles
        return self.missiles


class Rig:
    """A worker and a fake game that share one clock."""

    def __init__(self, fake=FakeGame, **game):
        self.game, self.mem, self.problem, self.tries = fake(**game), Memory(), None, 0
        self.gone, self.address, self.threats = False, 0x5000, Threats()
        self.worker = Worker(self.connect, lambda pid: self.game, self.game.hotkeys, now=lambda: self.game.t,
                             make_threats=lambda mem, address: self.threats,
                             **({"make_gear": lambda mem, address: self.game} if hasattr(self.game, "gear") else {}))
        self.worker.set_ident(6165)

    def connect(self, ident):
        self.tries += 1
        if self.problem:
            raise self.problem
        return self.mem, self

    def read(self):
        return None if self.gone else self.game.state()

    def run(self, seconds, until=lambda s: False):
        end = self.game.t + seconds
        while self.game.t < end:
            self.worker.step()
            if until(self.worker.status):
                break
            self.game.run(0.05)
        return self.worker.status

    def press(self, *keys):
        self.game.wanted_keys += keys
        return self.run(0.1)


class WorkerTest(unittest.TestCase):
    def test_record_by_hand_then_fly_it(self):
        rig = Rig()
        self.assertTrue(rig.run(0.2).connected)
        self.assertEqual(rig.press("record").mode, "recording")
        for way in range(0, int(CANYON.length), 14):        # the player flies the canyon
            rig.game.pos = CANYON.at(way)
            rig.worker.step()
        s = rig.press("record")
        self.assertEqual((s.mode, s.good), ("idle", True))
        route = rig.worker.recorded.get_nowait()
        self.assertAlmostEqual(route.length, CANYON.length, delta=150)

        rig.game.pos, rig.game.dir, rig.game.up = CANYON.points[0], (-1.0, 0.0, 0.0), (0.0, 1.0, 0.0)
        rig.worker.choose(route)
        rig.worker.step()
        self.assertEqual(rig.press("start").mode, "flying")
        s = rig.run(90, until=lambda s: s.good)
        self.assertIn("small circle", s.text)
        self.assertLess(math.dist(rig.game.pos, SPOT), 250)
        rig.run(1.2)
        rig.game.at = (0.2, 0.2)
        s = rig.run(0.05)
        self.assertEqual((s.mode, s.good, rig.game.down), ("idle", True, set()))
        self.assertGreater(len(rig.worker.report["trace"]), 100)

    def test_move_the_spot_and_fly_there(self):
        for landed in (False, True):
            rig = Rig(pos=(SPOT[0] + 200, SPOT[1], SPOT[2] + 100))
            real, rig.game.stopped = rig.game.state, True
            if landed:
                rig.game.state = lambda: real()._replace(phase=5)
            rig.run(0.2)
            rig.worker.choose(CANYON, [CANYON])
            s = rig.press("spot")
            self.assertEqual((s.mode, s.good), ("idle", True), s.text)
            route, rig.game.state = rig.worker.recorded.get_nowait(), real
            self.assertEqual(route.points[-1], (SPOT[0] + 200, SPOT[1] + 100 * landed, SPOT[2] + 100))
            rig.worker.choose(route, [CANYON, route])
            rig.worker.plan(3, False)
            rig.game.pos, rig.game.dir, rig.game.up = CANYON.points[0], (-1.0, 0.0, 0.0), (0.0, 1.0, 0.0)
            rig.worker.step()
            self.assertEqual(rig.press("start").mode, "flying")
            rig.run(90, until=lambda s: s.good)
            self.assertLess(math.dist(rig.game.pos, route.points[-1]), 75)

    def test_the_old_spot_is_not_the_new_one(self):
        rig = Rig(pos=SPOT)
        rig.run(0.2)
        route = CANYON.ending_at((SPOT[0] + 200, SPOT[1], SPOT[2] + 150), "new")
        rig.worker.plan(3, False)
        rig.worker.choose(CANYON, [CANYON, route])
        self.assertEqual(rig.press("start").mode, "idle")           # it is there already
        rig.press("stop")
        rig.worker.choose(route, [CANYON, route])
        self.assertEqual(rig.press("start").mode, "flying")
        s = rig.run(20, until=lambda s: s.good)
        self.assertIn("small circle", s.text)
        rig.game.pos = SPOT
        self.assertIs(pick_route(route, [CANYON, route], rig.game.state()), route)

    def test_reasons_not_to_move_the_spot(self):
        rig = Rig()
        rig.game.stopped = True
        rig.run(0.2)
        self.assertIn("Record a route", rig.press("spot").text)
        rig.worker.choose(CANYON, [CANYON])
        self.assertIn("too near", rig.press("spot").text)           # at the start of it
        rig.game.pos, rig.game.map = SPOT, 9
        rig.run(0.1)
        self.assertIn("is for map 3003", rig.press("spot").text)
        rig.game.map = 3003
        rig.run(0.1)
        rig.worker.plan(3, False)
        rig.press("start")
        self.assertIn("Press End first", rig.press("spot").text)
        rig.press("stop")
        rig.game.hp = 0.0
        rig.run(0.1)
        self.assertIn("dead", rig.press("spot").text)
        self.assertTrue(rig.worker.recorded.empty())

    def test_a_recording_at_the_spot_makes_the_route_longer(self):
        rig = Rig(pos=SPOT)
        rig.run(0.2)
        rig.worker.choose(CANYON, [CANYON])
        s = rig.press("record")
        self.assertIn(f"makes “{CANYON.name}” longer", s.text)
        for i in range(60):
            rig.game.pos = (SPOT[0] + 20 * i, SPOT[1], SPOT[2])
            rig.worker.step()
        self.assertIn("m so far. This makes", rig.worker.status.text)
        self.assertTrue(rig.press("record").good)
        route = rig.worker.recorded.get_nowait()
        self.assertEqual((route.points[0], route.points[-1][0]), (CANYON.points[0], SPOT[0] + 1180))
        self.assertIn("longer", route.name)

    def flying(self, **game):
        rig = Rig(**game)
        rig.run(0.2)
        rig.worker.choose(CANYON)
        rig.worker.start()
        self.assertEqual(rig.run(5).mode, "flying")
        rig.game.down.add(KEY_S)
        return rig

    def test_f10_stops_even_with_f9_at_the_same_time(self):
        for keys in (("stop",), ("start", "stop"), ("stop", "start")):
            rig = self.flying()
            self.assertEqual((rig.press(*keys).mode, rig.game.down, rig.game.at), ("idle", set(), (0, 0)))

    def test_losing_the_ship_releases_and_comes_back(self):
        rig = self.flying()
        rig.gone = True
        s = rig.run(0.05)
        self.assertEqual((s.mode, s.good, rig.game.down), ("idle", False, set()))
        rig.gone = False
        self.assertTrue(rig.run(3).connected)
        self.assertEqual(rig.worker.status.mode, "flying")  # training is still on

    def test_an_unexpected_error_releases_everything(self):
        rig = self.flying()
        rig.game.cursor = None
        s = rig.run(0.05)
        self.assertEqual((s.mode, s.good, rig.game.down), ("idle", False, set()))

    def test_waits_for_the_game_window(self):
        rig = Rig()
        rig.run(0.2)
        rig.worker.choose(CANYON)
        rig.game.front = False
        rig.worker.start()
        self.assertEqual(rig.run(10).mode, "waiting")
        self.assertEqual((rig.game.pressed, rig.game.at), ([], (0, 0)))
        s = rig.run(25)
        self.assertEqual((s.mode, s.good), ("idle", False))

    def test_hotkeys_in_another_program(self):
        rig = Rig()
        rig.run(0.2)
        rig.worker.choose(CANYON)
        rig.game.front = False
        self.assertEqual((rig.press("record").mode, rig.press("start").mode), ("idle", "idle"))
        rig.worker.start()
        rig.run(0.2)
        self.assertEqual(rig.press("stop").mode, "idle")

    def test_flies_on_when_the_ship_was_gone_for_a_moment(self):
        for gap, training, wanted in ((0.1, True, "flying"), (20, True, "flying"), (90, True, "idle"),
                                      (0.1, False, "idle")):
            with self.subTest((gap, training)):
                rig = Rig()
                rig.worker.choose(CANYON, [CANYON])
                rig.game.pos = CANYON.points[0]
                rig.run(0.2)
                rig.worker.start()
                self.assertEqual(rig.run(3).mode, "flying")
                rig.worker._set(watching=training)
                rig.gone = True
                rig.problem = GameError("Waiting for the game.")
                rig.run(gap)
                self.assertEqual(rig.worker.status.mode, "idle")
                rig.gone, rig.problem = False, None
                self.assertEqual(rig.run(3).mode, wanted)
        rig.press("stop")

    def test_f10_while_the_ship_is_gone(self):
        rig = Rig()
        rig.worker.choose(CANYON, [CANYON])
        rig.game.pos = CANYON.points[0]
        rig.run(0.2)
        rig.worker.start()
        rig.run(3)
        rig.gone = True
        rig.run(0.1)
        rig.press("stop")
        rig.gone = False
        self.assertEqual(rig.run(5).mode, "idle")

    def test_marks_for_missiles(self):
        from tests.fake_city import FakeCity
        city = FakeCity()
        city.push_to_city()
        rig, view, eye = Rig(), city.read_camera(), mock.Mock()
        eye.read.return_value = view
        rig.worker._make_eye = lambda mem: eye
        self.assertEqual(rig.worker.marks(), [])
        front = tuple(2 * p - e for p, e in zip(city.pos, view.eye()))
        back = tuple(2 * e - p + 5 for p, e in zip(city.pos, view.eye()))
        rig.threats.missiles = (Missile(300, "behind", 1.5, 1, back, True), Missile(200, "ahead", None, 2, front, True),
                                Missile(900, "ahead", None, 1, back, True))
        rig.run(0.1)
        first, second = rig.worker.marks()
        self.assertEqual((first.count, first.away, first.seconds, second.count, second.out), (2, 300, 1.5, 1, None))
        self.assertAlmostEqual(math.hypot(*first.out), 1.0)
        self.assertTrue(any("attacker known for 3 of 3" in what for _, what in rig.worker.log))
        eye.read.side_effect = OSError("closed")
        self.assertIsNone(rig.worker.marks())

    def test_no_camera_is_not_asked_all_the_time(self):
        rig, asked = Rig(), []
        rig.worker._make_eye = lambda mem: asked.append(1) or 1 / 0
        rig.threats.missiles = (Missile(300, "behind", 1.5),)
        s = rig.run(9)
        self.assertEqual((len(asked), len(s.missiles), rig.worker.marks()), (1, 1, None))

    def test_trouble_with_missiles_does_not_disturb_a_flight(self):
        rig = self.flying()
        rig.threats.missiles = (1, 2)
        self.assertEqual(rig.run(0.1).missiles, (1, 2))
        rig.threats.missiles = ValueError("broken")
        s = rig.run(15)
        self.assertEqual((s.mode, s.missiles), ("flying", ()))
        self.assertEqual(sum("missiles: broken" in what for _, what in rig.worker.log), 1)
        rig.threats.missiles = (1,)
        self.assertEqual(rig.run(11).missiles, (1,))            # found again later
        rig.gone = True
        self.assertEqual(rig.run(0.05).missiles, ())

    def test_start_puts_the_game_in_front(self):
        rig = Rig()
        rig.run(0.2)
        rig.worker.choose(CANYON)
        rig.game.front, rig.game.can_bring = False, True
        rig.worker.start()
        s = rig.run(1)
        self.assertEqual((s.mode, s.watching), ("flying", True))

    def test_start_on_another_map(self):
        rig = Rig(map_id=9011)
        rig.run(0.2)
        rig.worker.choose(CANYON)
        s = rig.press("start")
        self.assertEqual((s.mode, s.watching, s.good), ("idle", False, False))
        self.assertIn("you are on map 9011", s.text)

    def test_a_route_of_the_other_nation(self):
        rig = Rig()
        route = Route("a", 3003, CANYON.points, nation="ANI")
        rig.worker.choose(route, [route])
        rig.run(0.2)
        rig.worker.start()
        s = rig.run(0.2)
        self.assertEqual((s.mode, s.watching, s.text), ("idle", False, "This route is for ANI, but your character is BCU."))
        for nation in ("ANI", ""):
            rig.game.nation = nation
            rig.run(0.2)
            rig.worker.start()
            self.assertTrue(rig.run(0.2).watching)
            rig.worker.stop()
            rig.run(0.2)

    def test_nothing_to_fly_or_not_in_game(self):
        rig = Rig()
        rig.problem = GameError("Waiting for the game.")
        for order in (rig.worker.start, rig.worker.record):
            order()
            self.assertIn("Not in the game", rig.run(0.1).text)
        rig.problem = None
        rig.run(3)
        self.assertIn("Record a route first", rig.press("start").text)

    def test_keeps_trying_but_not_against_anti_cheat(self):
        rig = Rig()
        rig.problem = GameError("Waiting for the game.")
        self.assertEqual(rig.run(9).game, "Waiting for the game.")
        self.assertIn(rig.tries, (4, 5))
        rig.problem, rig.tries = AntiCheatActive("Off."), 0
        self.assertEqual(rig.run(60).game, "Off.")
        self.assertEqual(rig.tries, 1)

    def test_changing_the_id_connects_again(self):
        rig = Rig()
        rig.run(0.2)
        rig.worker.set_ident(1)
        rig.run(0.2)
        self.assertEqual((rig.tries, rig.mem.closed), (2, 1))

    def test_closing_while_flying_releases_everything(self):
        rig = self.flying()
        rig.worker._now, rig.worker._sleep = time.monotonic, lambda s: time.sleep(0.001)
        rig.worker.open()
        rig.worker.close()
        rig.worker.close()
        self.assertEqual((rig.game.down, rig.worker.status.mode, rig.mem.closed), (set(), "idle", 1))
