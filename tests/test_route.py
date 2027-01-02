import json
import tempfile
import unittest
from pathlib import Path

from acetrainer.route import Recorder, Route, RouteError, Store, continues, flat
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


class NewSpotTest(unittest.TestCase):
    """The route found live: it ends with the landing, straight down to the ground."""
    route = Route("a", 3003, [(1000, 900, 9000), (1000, 900, 5000), (2000, 660, 2000), (2000, 530, 2000)])

    def highest(self, route, since):
        return min(p[1] for p in route.points[since:-1])

    def test_a_little_further_does_not_go_along_the_ground(self):
        for pos in ((2000, 530, 1700), (2150, 530, 2000), (1700, 560, 1800), (2000, 530, 2000)):
            new = self.route.ending_at(pos, "b")
            self.assertEqual((new.name, new.map, new.points[-1], new.exact), ("b", 3003, pos, True))
            self.assertGreater(new.points[-2][1], 655)              # it leaves the old one before the landing
            self.assertLess(new.last(), flat(self.route.points[-1], pos) + 200)
        self.assertEqual((len(self.route.points), self.route.exact), (4, False))

    def test_on_the_way_it_is_cut_there(self):
        new = self.route.ending_at((1100, 800, 7000), "b")
        self.assertEqual((new.points[0], new.points[-1], len(new.points)), ((1000, 900, 9000), (1100, 800, 7000), 3))
        self.assertAlmostEqual(new.length, 2000, delta=100)

    def test_too_near_to_the_start(self):
        with self.assertRaisesRegex(RouteError, "too near"):
            self.route.ending_at((1000, 700, 8800), "b")

    def test_a_recording_from_the_spot_makes_it_longer(self):
        for height in (530, 640):                       # begun on the ground, or while circling
            r = Recorder(self.route)
            for i in range(41):
                r.add(at(2000 + 20 * i, min(700, height + 8 * i), 1950))
            new = r.finish("b")
            self.assertEqual((new.points[0], new.exact), (self.route.points[0], False))
            self.assertAlmostEqual(new.points[-1][0], 2800)
            self.assertGreater(self.highest(new, 1), 540)       # not down to the ground in between
            self.assertAlmostEqual(new.length, self.route.length + 800, delta=250)
        r = Recorder(self.route)
        r.add(at(2000, 530, 1950))
        with self.assertRaisesRegex(RouteError, "short"):
            r.finish("b")

    def test_when_a_recording_goes_on(self):
        for state, wanted in ((at(2000, 530, 2000), True), (at(2200, 700, 1900), True), (at(2000, 530, 1600), False),
                              (at(1000, 900, 9000), False), (at(2000, 530, 2000, map_id=9), False)):
            self.assertEqual(continues(self.route, state), wanted, state.pos)
        self.assertFalse(continues(None, at(1)))
        loop = Route("round", 3003, [(1000, 600, 5000), (3000, 600, 5000), (1100, 600, 5100)])
        self.assertFalse(continues(loop, at(1010, z=5010)))         # there it is a new one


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


class NationTest(unittest.TestCase):
    def record(self, nation, after=None):
        recorder = Recorder(after)
        for x in range(5000, 7000, 90):
            recorder.add(at(x)._replace(nation=nation))
        return recorder.finish("r")

    def test_a_recording_is_for_the_nation_of_the_player(self):
        route = self.record("ANI")
        self.assertEqual([route.suits(n) for n in ("ANI", "BCU", "")], [True, False, True])
        self.assertTrue(self.record("").suits("BCU"))                   # not known: for all
        self.assertEqual(route.ending_at((6500, 600, 5200), "s").nation, "ANI")
        longer = Recorder(route)
        for x in range(7000, 7500, 90):
            longer.add(at(x))
        self.assertEqual(longer.finish("l").nation, "ANI")

    def test_it_is_saved(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Store(folder)
            for nation in ("ANI", "BCU", ""):
                route = self.record(nation)
                store.save(route)
                self.assertEqual(store.read(route.path).nation, nation)
                data = json.loads(route.path.read_text("utf-8"))
                for other, read in (("XYZ", ""), ([], ""), (None, "")):
                    route.path.write_text(json.dumps({**data, "nation": other}), "utf-8")
                    self.assertEqual(store.read(route.path).nation, read)
                del data["nation"]
                route.path.write_text(json.dumps(data), "utf-8")
                self.assertEqual(store.read(route.path).nation, "BCU")       # from before 0.23


class StoreTest(unittest.TestCase):
    def test_export_and_import(self):
        with tempfile.TemporaryDirectory() as folder:
            store, out = Store(Path(folder) / "here"), Path(folder) / "sent.json"
            route = Route("Bãi", 3003, [(1, 2, 3), (900, 2, 3)], exact=True)
            store.save(route)
            before = route.path
            store.write(route, out)
            self.assertEqual(route.path, before)
            got = store.read(out)
            self.assertEqual((got.name, got.map, got.points, got.exact, got.path), ("Bãi", 3003, route.points, True, None))
            store.save(got)
            self.assertEqual([r.exact for r in store.load()[0]], [True, True])
            for text in ("", "[1]", "{}", '{"name": "x", "map": Infinity, "points": [[1, 2, 3], [4, 5, 6]]}',
                         '{"name": "x", "map": 1, "points": [[1, 2, 3], [4, 5, NaN]]}', '{"id": 5}', "[" * 100000):
                out.write_text(text, "utf-8")
                with self.assertRaisesRegex(RouteError, "not a route"):
                    store.read(out)
            out.write_bytes(b"\xff\xfe\x00")
            with self.assertRaisesRegex(RouteError, "not a route"):
                store.read(out)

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
