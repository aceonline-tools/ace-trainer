import json
import tempfile
import unittest
from pathlib import Path

from acetrainer.route import Recorder, Route, RouteError, Store
from acetrainer.state import State


def at(x, y=600, z=5000, hp=900, map_id=3003):
    return State((float(x), float(y), float(z)), (1, 0, 0), (0, 1, 0), hp, 900, map_id, 0)


class RouteTest(unittest.TestCase):
    def setUp(self):
        self.route = Route("a", 3003, [(0, 0, 0), (1000, 0, 0), (1000, 0, 500)])

    def test_place_along_the_route(self):
        self.assertEqual(self.route.length, 1500)
        self.assertEqual(self.route.at(250), (250, 0, 0))
        self.assertEqual(self.route.at(1200), (1000, 0, 200))
        self.assertEqual((self.route.at(-5), self.route.at(9999)), ((0, 0, 0), (1000, 0, 500)))

    def test_closest_place(self):
        self.assertEqual(self.route.project((400, 30, 0)), (30, 400))
        self.assertEqual(self.route.project((1040, 0, 300)), (40, 1300))

    def test_progress_does_not_jump_to_a_later_part_nearby(self):
        there_and_back = Route("b", 1, [(0, 0, 0), (3000, 0, 0), (3000, 0, 50), (0, 0, 50)])
        self.assertEqual(there_and_back.project((500, 0, 45), 400, 1000)[1], 500)

    def test_unusable_points(self):
        for points in ([], [(1, 2, 3)], [(1, 2), (3, 4)], [(1, 2, 3), (float("nan"), 0, 0)]):
            with self.assertRaises(RouteError):
                Route("x", 1, points)


class RecorderTest(unittest.TestCase):
    def test_saves_a_point_every_100_units_and_the_end(self):
        r = Recorder()
        for x in range(1000, 1655, 15):
            r.add(at(x))
        route = r.finish("spot")
        self.assertEqual((route.map, route.points[0][0], route.points[-1][0]), (3003, 1000, 1645))
        gaps = [b[0] - a[0] for a, b in zip(route.points, route.points[1:])]
        self.assertTrue(all(100 <= g < 115 for g in gaps[:-1]), gaps)

    def test_refused(self):
        for bad, words in ((at(1010, hp=0), "died"), (at(1010, map_id=2), "changed map"), (at(4000), "warped"),
                           (at(1010, z=100), "edge")):
            r = Recorder()
            r.add(at(1000, z=bad.pos[2] + 50))
            with self.assertRaisesRegex(RouteError, words):
                r.add(bad)

    def test_too_short(self):
        for places in ((), (1000,), (1000, 1300)):
            r = Recorder()
            for x in places:
                r.add(at(x))
            with self.assertRaisesRegex(RouteError, "short"):
                r.finish("x")


class StoreTest(unittest.TestCase):
    def test_round_trip_rename_delete_and_damaged_files(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Store(Path(folder) / "new")
            self.assertEqual(store.load(), ([], []))
            route = Route("Hẻm núi: phía đông?", 3003, [(1, 2, 3), (900, 2, 3)])
            store.save(route)
            route.name = "Bãi 2"
            store.save(route)
            for name, text in (("route-1.json", '{"name": "x", "map"'), ("route-2.json", "[]"),
                               ("route-3.json", json.dumps({"name": "x", "map": 1, "points": [[1, 2, 3]]}))):
                (store.folder / name).write_text(text, "utf-8")
            routes, bad = store.load()
            self.assertEqual([(r.name, r.map, r.points) for r in routes], [("Bãi 2", 3003, route.points)])
            self.assertEqual(len(bad), 3)
            store.delete(routes[0])
            store.delete(routes[0])
            self.assertEqual(store.load()[0], [])
