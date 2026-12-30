import math
import unittest

from acetrainer.respawn import KEY_ESC, pick_route
from acetrainer.route import Route
from tests.fake import FakeGame
from tests.test_flight import CANYON, SPOT, STRAIGHT
from tests.test_worker import Rig


class ReturnTest(unittest.TestCase):
    def hunting(self, limit=3, routes=(CANYON,)):
        rig = Rig(pos=SPOT)
        rig.worker.choose(routes[0], routes)
        rig.run(0.1)
        rig.worker.plan(limit, False)
        rig.worker.start()
        s = rig.run(0.2)
        self.assertEqual((s.mode, s.watching, rig.game.pressed), ("idle", True, []))
        return rig

    def die(self, rig):
        rig.game.hp, rig.game.down = 0.0, set()

    def take_over(self, rig):
        rig.run(1.5)
        rig.game.at = (0.2, 0.2)
        self.assertEqual(rig.run(0.05).mode, "idle")

    def comes_back(self, rig):
        s = rig.run(90, until=lambda s: s.good is not None)
        self.assertIn("small circle", s.text)
        self.assertLess(math.dist(rig.game.pos, SPOT), 250)

    def test_dies_and_comes_back(self):
        rig = self.hunting()
        self.die(rig)
        s = rig.run(7.5)
        self.assertEqual((s.mode, rig.game.pressed), ("respawning", []))        # hands off for 8 seconds
        self.comes_back(rig)
        self.assertEqual(rig.game.pressed.count(KEY_ESC), 1)
        self.take_over(rig)
        self.assertTrue(rig.worker.status.watching)

    def test_not_started_means_hands_off(self):
        rig = Rig(pos=SPOT)
        rig.worker.choose(CANYON, [CANYON])
        rig.run(0.1)
        self.die(rig)
        self.assertEqual((rig.run(30).mode, rig.game.pressed, rig.game.at), ("idle", [], (0, 0)))

    def test_player_presses_esc_first(self):
        rig = self.hunting()
        self.die(rig)
        rig.run(3)
        rig.game.tap(KEY_ESC)
        self.comes_back(rig)
        self.assertEqual(rig.game.pressed.count(KEY_ESC), 1)        # a second one would open a menu

    def test_esc_that_does_nothing(self):
        rig = self.hunting()
        rig.game.esc_needed = 3
        self.die(rig)
        self.comes_back(rig)
        rig = self.hunting()
        rig.game.esc_needed = 99
        self.die(rig)
        s = rig.run(120)
        self.assertEqual((s.mode, s.good, rig.game.pressed), ("idle", False, [KEY_ESC] * 4))

    def test_dying_on_the_way_and_while_circling(self):
        rig = self.hunting()
        self.die(rig)
        rig.run(25, until=lambda s: s.mode == "flying")
        rig.run(10)
        self.die(rig)
        self.assertEqual(rig.run(1).mode, "respawning")
        self.comes_back(rig)
        self.die(rig)
        self.assertEqual(rig.run(1).mode, "respawning")
        self.comes_back(rig)

    def test_too_many_deaths_in_a_row(self):
        rig = self.hunting(limit=2)
        for _ in range(2):
            self.die(rig)
            rig.run(1)
            self.comes_back(rig)
            self.take_over(rig)
        pressed = list(rig.game.pressed)
        self.die(rig)
        s = rig.run(60)
        self.assertEqual((s.mode, s.watching, s.good, rig.game.pressed), ("idle", False, False, pressed))

    def test_hunting_for_five_minutes_starts_the_count_again(self):
        rig = self.hunting(limit=1)
        for _ in range(3):
            self.die(rig)
            rig.run(1)
            self.comes_back(rig)
            self.take_over(rig)
            rig.game.t += 301
            self.assertTrue(rig.run(0.1).watching)

    def test_f10_stops_everything(self):
        for seconds in (3, 15):         # before Esc, and while flying
            rig = self.hunting()
            self.die(rig)
            rig.run(seconds)
            s = rig.press("stop")
            self.assertEqual((s.mode, s.watching, rig.game.down, rig.game.at), ("idle", False, set(), (0, 0)))
            pressed = list(rig.game.pressed)
            self.assertEqual((rig.run(30).mode, rig.game.pressed), ("idle", pressed))
        rig = self.hunting()
        self.assertFalse(rig.press("stop").watching)

    def test_started_while_dead(self):
        rig = Rig(pos=SPOT)
        rig.worker.choose(CANYON, [CANYON])
        rig.worker.plan(1, False)
        self.die(rig)
        self.assertEqual(rig.run(5).mode, "idle")
        self.assertEqual(rig.press("start").mode, "respawning")
        self.comes_back(rig)

    def test_start_again_after_too_many_deaths(self):
        rig = self.hunting(limit=1)
        self.die(rig)
        self.comes_back(rig)
        self.take_over(rig)
        self.die(rig)
        self.assertFalse(rig.run(2).watching)
        s = rig.press("start")
        self.assertEqual((s.mode, s.watching, s.returns), ("respawning", True, 1))

    def test_game_not_in_front(self):
        rig = self.hunting()
        rig.game.front = False
        self.die(rig)
        s = rig.run(300)
        self.assertEqual((s.mode, rig.game.pressed, rig.game.beeps, rig.game.at), ("respawning", [], 1, (0, 0)))
        rig.game.front = True
        rig.run(0.5)
        rig.game.front = False          # away again after Esc: it waits, however long
        self.assertEqual(rig.run(40).mode, "waiting")
        rig.game.front = True
        self.comes_back(rig)

    def test_ship_replaced_while_respawning(self):
        rig = self.hunting()
        self.die(rig)
        rig.run(9)
        rig.gone, tries = True, rig.tries
        rig.run(5)
        rig.gone = False
        self.comes_back(rig)
        self.assertGreater(rig.tries, tries)
        rig = self.hunting()
        self.die(rig)
        rig.run(2)
        rig.gone = True
        s = rig.run(70)
        self.assertEqual((s.mode, s.good), ("idle", False))

    def test_other_maps(self):
        rig = self.hunting()
        rig.game.home_map = 2001
        self.die(rig)
        s = rig.run(30)
        self.assertEqual((s.mode, s.good, rig.game.at), ("idle", False, (0, 0)))
        self.assertIn("2001", s.text)
        rig = self.hunting()
        rig.game.map = 2001
        self.die(rig)
        self.assertEqual((rig.run(30).mode, rig.game.pressed), ("idle", []))

    def test_picks_the_nearest_route_to_the_same_spot(self):
        elsewhere = Route("other spot", 3003, [(9830, 650, 5720), (9000, 650, 9000)])
        south = Route("south", 3003, [(2000, 600, 9000), (1900, 500, 900)])
        routes = [CANYON, elsewhere, south, Route("other map", 2001, STRAIGHT.points)]
        self.assertIs(pick_route(CANYON, routes, FakeGame().state()), CANYON)
        self.assertIs(pick_route(CANYON, routes, FakeGame((2000, 600, 8800)).state()), south)
        self.assertIs(pick_route(elsewhere, routes, FakeGame((2000, 600, 8800)).state()), elsewhere)
        self.assertIsNone(pick_route(None, routes, FakeGame().state()))
