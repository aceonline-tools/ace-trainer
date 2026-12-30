import math
import random
import unittest

from acetrainer.flight import KEY_S, KEY_W, Flight, Stopped
from acetrainer.route import Recorder, Route
from tests.fake import FakeGame

START, SPOT = (9830, 650, 5720), (1852, 496, 850)      # the real respawn place and training spot


def bend(points, per_leg=30):
    """A smooth route through the points."""
    out = []
    for i in range(len(points) - 1):
        p = [points[max(0, i - 1)], points[i], points[i + 1], points[min(len(points) - 1, i + 2)]]
        for s in range(per_leg):
            t = s / per_leg
            out.append(tuple(0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t
                                    + (3 * b - a - 3 * c + d) * t ** 3) for a, b, c, d in zip(*p)))
    return out + [points[-1]]


CANYON = Route("canyon", 3003, bend([START, (8200, 700, 5600), (7000, 1200, 4300), (5600, 900, 4500),
                                     (4300, 1500, 3000), (3000, 800, 2600), SPOT]))
STRAIGHT = Route("straight", 3003, [START, SPOT])


def fly(route, game, seconds=120, step=lambda: 0.05, during=lambda game: None):
    """Fly until it stops. Returns (what it said, furthest off the route after joining, seconds)."""
    flight, worst, steady = Flight(route, game), 0.0, 0.0
    while game.t < seconds:
        try:
            flight.step(game.state(), game.t)
        except Stopped as e:
            return e, worst, game.t
        if flight.circling:
            game.front = False          # hand over at once; circling has its own test
            continue
        steady = steady + 1 if flight.off < 60 else 0 if steady < 20 else steady
        worst = max(worst, flight.off if steady >= 20 else 0)       # after joining, and staying joined
        during(game)
        game.run(step())
    raise AssertionError(f"still flying after {seconds} s, at {flight.way:.0f} of {route.length:.0f}")


class FlightTest(unittest.TestCase):
    def arrives(self, route, game, closest, **more):
        end, worst, seconds = fly(route, game, **more)
        self.assertTrue(end.arrived, end)
        self.assertLess(worst, closest)
        self.assertLess(math.dist(game.pos, route.points[-1]), 200)
        self.assertEqual((game.down, game.beeps), (set(), 1))
        return seconds

    def test_real_distance_in_about_half_a_minute(self):
        self.assertLess(self.arrives(STRAIGHT, FakeGame(), 60), 36)

    def test_bends_and_climbs(self):
        self.arrives(CANYON, FakeGame(), 60)

    def test_other_gears_turn_differently(self):
        for agility in (0.5, 0.7, 1.5, 2.0):
            with self.subTest(agility):
                self.arrives(CANYON, FakeGame(agility=agility), 100)

    def test_other_engines(self):
        for cruise, agility, closest in ((120, 1.0, 100), (200, 0.7, 100), (400, 0.75, 100), (500, 1.0, 100),
                                         (650, 1.0, 150)):
            with self.subTest(cruise=cruise, agility=agility):
                self.arrives(CANYON, FakeGame(cruise=cruise, agility=agility), closest)

    def test_busy_pc(self):
        r = random.Random(1)
        self.arrives(CANYON, FakeGame(), 80, step=lambda: r.choice((0.05, 0.05, 0.07, 0.1, 0.2)))

    def test_any_starting_direction(self):
        r = random.Random(2)
        for i in range(60):
            d = [r.gauss(0, 1) for _ in range(3)]
            side = [r.gauss(0, 1) for _ in range(3)]
            across = sum(a * b for a, b in zip(d, side)) / sum(a * a for a in d)
            up = [b - across * a for a, b in zip(d, side)]
            with self.subTest(i):
                self.arrives(CANYON, FakeGame(direction=d, up=up), 100)

    def test_joins_halfway_and_from_the_side(self):
        for way, away in ((3000, 0), (5000, 400), (7000, 900)):
            x, y, z = CANYON.at(way)
            with self.subTest(way):
                self.arrives(CANYON, FakeGame((x, y + away, z), (1, 0, 0)), 150)

    def test_joins_from_any_distance(self):
        r = random.Random(3)
        for away in (1500, 3000, 6000):
            for i in range(8):
                a, x, y, z = r.uniform(0, 6.28), *CANYON.at(r.uniform(0, 8000))
                with self.subTest((away, i)):
                    place = (x + away * math.cos(a), y + r.uniform(-300, 1500), z + away * math.sin(a))
                    self.arrives(CANYON, FakeGame(place, (r.gauss(0, 1), 0, r.gauss(0, 1))), 200)
        for height in (1500, 3000, -3000):
            x, y, z = CANYON.at(3000)
            with self.subTest(height):
                self.arrives(CANYON, FakeGame((x, y + height, z)), 200)

    def test_thrown_far_off_it_comes_back(self):
        for away in (250, 900, 2500):
            def hit(game):
                if 10 < game.t < 10.04:
                    game.pos = (game.pos[0], game.pos[1] + 250, game.pos[2] + away)
                    game.dir, game.up = (0.0, 0.0, 1.0), (0.0, 1.0, 0.0)
            with self.subTest(away):
                end, _, _ = fly(CANYON, FakeGame(), during=hit)
                self.assertTrue(end.arrived, end)

    def test_moving_the_mouse_and_pressing_keys_does_not_stop_it(self):
        r = random.Random(4)

        def meddle(game):
            game.at = (game.at[0] + r.uniform(-0.3, 0.3), game.at[1] + r.uniform(-0.3, 0.3))
            if r.random() < 0.3:
                game.down.discard(KEY_S)
        self.arrives(CANYON, FakeGame(), 100, during=meddle)

    def test_flies_a_route_recorded_from_a_flight(self):
        game, recorder = FakeGame(), Recorder()
        fly(CANYON, game, during=lambda g: recorder.add(g.state()))
        self.arrives(recorder.finish("again"), FakeGame(), 60)

    def test_waits_at_the_spot_in_a_small_circle(self):
        game = FakeGame()
        flight = Flight(CANYON, game)
        places = []
        while game.t < 100:
            flight.step(game.state(), game.t)
            game.run(0.05)
            if flight.circling:
                places.append(game.pos)
        self.assertGreater(len(places), 900)
        self.assertLess(max(math.dist(p, SPOT) for p in places), 700)
        later = places[200:]
        self.assertLess(max(p[1] for p in later) - min(p[1] for p in later), 40)
        self.assertIn(KEY_S, game.down)
        game.at = (0.1, 0.1)            # the player takes the mouse, now that it has arrived
        with self.assertRaises(Stopped) as e:
            flight.step(game.state(), game.t)
        self.assertTrue(e.exception.arrived)
        self.assertEqual((game.down, game.at), (set(), (0.1, 0.1)))

    def test_ship_that_was_stopped_is_started(self):
        game = FakeGame()
        game.stopped = True
        self.arrives(STRAIGHT, game, 60)
        self.assertEqual(game.pressed, [KEY_W])


class StopTest(unittest.TestCase):
    """Each reason to stop, always with everything released."""

    def stops(self, words, change, game=None, route=CANYON):
        game = game or FakeGame()

        def during(g):
            if g.t > 5:
                g.down.add(KEY_S)
                change(g)
        end, _, _ = fly(route, game, during=during)
        self.assertFalse(end.arrived)
        self.assertRegex(str(end), words)
        self.assertEqual(game.down, set())
        return game

    def test_death(self):
        self.stops("died", lambda g: setattr(g, "hp", 0))

    def test_other_map(self):
        self.stops("map 2001", lambda g: setattr(g, "map", 2001))

    def test_window_not_in_front(self):
        self.stops("front", lambda g: setattr(g, "front", False))

    def test_wall_centres_the_mouse(self):
        game = self.stops("not moving", lambda g: setattr(g, "wall_x", 8600))
        self.assertEqual(game.at, (0, 0))

    def test_not_getting_further(self):
        def back(g):
            g.pos = (8000 + 250 * math.sin(2 * g.t), 700, 5600)
        self.stops("further", back)
