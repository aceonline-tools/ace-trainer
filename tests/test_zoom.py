"""Runs the view changes against a fake camera that behaves like the one in the 4.6 source."""
import math
import struct
import time
import unittest

from acetrainer import game, zoom
from acetrainer.view import View
from acetrainer.worker import UNSEEN
from acetrainer.zoom import NORMAL, Look, Zoom
from tests.test_game import BASE, HEAP, FakeMemory

AT, CITY = 0x9000, 1051


class GameMemory(FakeMemory):
    """A game with a camera behind a ship that stands still."""

    def __init__(self, slot=game.CAMERA_SLOT):
        super().__init__(game.SHIP_SLOT)
        name, col, vtable = 0x4010, 0x4100, 0x4200
        self.image[name:name + len(game.CAMERA_NAME)] = game.CAMERA_NAME
        struct.pack_into("<6I", self.image, col, 1, 0, 0, name - 16, 0, col)
        struct.pack_into("<Q", self.image, vtable, BASE + col)
        if slot is not None:
            struct.pack_into("<Q", self.image, slot, HEAP + AT)
        struct.pack_into("<Q", self.heap, AT, BASE + vtable + 8)
        self.writes, self.refuse, self.t = [], False, 0.0
        self.project()
        for at, value in ((384, 60), (388, 14.8), (460, 60), (464, 14.8), (488, 14.8), (492, 60), (504, 1), (508, 3)):
            self.put(at, value)

    def put(self, at, value):
        struct.pack_into("<f", self.heap, AT + at, value)

    def get(self, at):
        return struct.unpack_from("<f", self.heap, AT + at)[0]

    def project(self, fov=math.radians(72), aspect=16 / 9, near=1.0, far=100000.0):
        """SetProjParams"""
        x, y = zoom.scales(fov, aspect)
        d = far / (far - near)
        struct.pack_into("<20f", self.heap, AT + 208, fov, aspect, near, far,
                         x, 0, 0, 0, 0, y, 0, 0, 0, 0, d, 1, 0, 0, -near * d, 0)

    def follow(self, dt=1 / 60):
        """What CCamera::Tick does to distance, height and looking ahead."""
        d, h = (self.get(now) + (self.get(own) - self.get(now)) * dt for now, own in ((460, 384), (464, 388)))
        for at, value in ((460, d), (464, h), (488, h), (492, d), (504, min(1, self.get(504) + 0.005 * dt))):
            self.put(at, value)

    def write(self, address, data):
        if self.refuse:
            raise game.GameError("Windows did not allow it (error 5).")
        at = address - HEAP
        self.writes.append(at - AT)
        self.heap[at:at + len(data)] = data

    def fov(self):
        return math.degrees(2 * math.atan2(1, self.get(244)))

    def camera(self):
        return bytes(self.heap[AT:AT + zoom.SIZE])


class ZoomTest(unittest.TestCase):
    def make(self, **more):
        mem = GameMemory(**more)
        return mem, Zoom(7, lambda pid: mem, lambda pid: mem, now=lambda: mem.t)

    def test_fov_and_back(self):
        mem, z = self.make()
        before = mem.camera()
        z.step()
        self.assertEqual((mem.writes, z.status), ([], ""))          # nothing wanted, nothing opened
        self.assertIsNone(z._mem)
        z.hold(Look(fov=100), True)
        z.step()
        self.assertAlmostEqual(mem.fov(), 100, places=3)
        self.assertAlmostEqual(mem.get(244) / mem.get(224), 16 / 9, places=5)       # not stretched
        self.assertEqual((set(mem.writes), z.status), ({224, 244}, "The view is changed."))
        mem.writes.clear()
        z.step()
        self.assertEqual(mem.writes, [])                            # already there
        mem.project()                                               # the game sets it again, as when a map loads
        z.step()
        self.assertAlmostEqual(mem.fov(), 100, places=3)
        z.hold(NORMAL, True)
        z.step()
        self.assertEqual((mem.camera(), z._held), (before, set()))

    def test_everything_at_once_is_brought_back(self):
        for how in ("untick", "close", "city then close"):
            mem, z = self.make()
            before = mem.camera()
            z.hold(Look(150, 10_000_000, 80), True)
            z.step()
            self.assertEqual(set(mem.writes), zoom.OWN)
            if how == "untick":
                z.hold(NORMAL, True)
                z.step()
            elif how == "city then close":
                z.hold(NORMAL, False)
                z.step()
                self.assertAlmostEqual(mem.get(460), 300 * math.cos(math.radians(80)), places=3)    # not touched there
                mem.heap[AT + 460:AT + 508] = before[460:508]
            z.finish()
            self.assertEqual(mem.camera(), before, how)
            self.assertTrue(mem.closed)

    def test_odd_numbers(self):
        for fov in (1, 179, 181, 360, 720, 1000):
            mem, z = self.make()
            z.hold(Look(fov=fov), True)
            z.step()
            self.assertAlmostEqual((mem.fov() - fov + 180) % 360 - 180, 0, delta=0.51)
            view = View((1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1), mem.get(224), mem.get(244))
            self.assertTrue(view.usable(), fov)

    def test_distance_is_like_a_camera_further_back(self):
        def draw(mem, x, y, z):
            m = struct.unpack_from("<16f", mem.heap, AT + 224)
            c = [x * m[i] + y * m[4 + i] + z * m[8 + i] + m[12 + i] for i in range(4)]
            return [v / c[3] for v in c[:3]]

        plain = GameMemory()
        points = [(0, 0, 60), (30, -20, 90), (400, 250, 900), (-900, 100, 5000), (0, 0, 90000)]
        for distance in (60, 300, 5000, 1_000_000, 10_000_000):
            mem, z = self.make()
            z.hold(Look(distance=distance), True)
            z.step()
            turned = (1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1)
            view = View(turned, mem.get(224), mem.get(244), mem.get(284))
            self.assertAlmostEqual(view.eye()[2], 60 - distance)
            for x, y, ahead in points:
                got, real = draw(mem, x, y, ahead), draw(plain, x, y, ahead + distance - 60)
                self.assertAlmostEqual(got[0], real[0], places=4)
                self.assertAlmostEqual(got[1], real[1], places=4)
                self.assertTrue(0 < got[2] < 1)
                for a, b in zip(view.project((x, y, ahead)), ((1 + got[0]) / 2, (1 - got[1]) / 2)):
                    self.assertAlmostEqual(a, b, places=5)          # the labels follow the slid picture
            a, b = view.project((2000, 500, 700)), (2000, 500, 700)
            on = [e + d * (b[2] - view.eye()[2]) / view.ray(*a)[2] for e, d in zip(view.eye(), view.ray(*a))]
            self.assertLess(math.dist(on, b), 0.5)
            x, y, _ = view.arrow((900, 0, -50_000_000))
            self.assertAlmostEqual(2 * x - 1, draw(mem, 17.5, 0, 42)[0], places=5)

    def test_angle_is_held_against_the_game(self):
        mem, z = self.make()
        z.hold(Look(angle=80), True)
        for _ in range(100):
            z.step()
            mem.follow()
        self.assertGreater(math.degrees(math.atan2(mem.get(464), mem.get(460))), 79)
        self.assertLess(mem.get(504), 0.01)
        self.assertEqual((mem.get(384), round(mem.get(388), 3)), (60, 14.8))
        self.assertEqual(set(mem.writes), {460, 464, 504})
        z.hold(NORMAL, True)
        z.step()
        self.assertEqual((mem.get(460), round(mem.get(464), 3), mem.get(504)), (60, 14.8, 1))

    def test_far_view_from_the_top(self):
        mem, z = self.make()
        before = mem.camera()
        z.hold(Look(distance=1000, angle=88), True)
        for _ in range(100):
            z.step()
            mem.follow()
        self.assertEqual((mem.get(284), z.status), (940, "The view is changed."))
        self.assertGreater(math.degrees(math.atan2(mem.get(464), mem.get(460))), 87)
        z.hold(NORMAL, True)
        z.step()
        mem.follow()
        self.assertEqual(mem.camera(), before)

    def test_angle_is_refused_but_the_rest_works(self):
        for at, data, said in ((488, struct.pack("<f", 99), "cannot be changed"), (409, b"\1", "third-person")):
            mem, z = self.make()
            mem.heap[AT + at:AT + at + len(data)] = data
            z.hold(Look(fov=90, angle=45), True)
            z.step()
            self.assertIn(said, z.status)
            self.assertEqual(set(mem.writes), {224, 244})
        mem, z = self.make()
        z.hold(Look(angle=45), False)
        z.step()
        self.assertEqual(mem.writes, [])

    def test_gives_up_when_refused_or_undone(self):
        mem, z = self.make()
        mem.refuse = True
        z.hold(Look(fov=90), True)
        z.step()
        self.assertIn("Windows did not allow it", z.status)
        mem.refuse = False
        z.step()
        self.assertEqual(mem.writes, [])                            # only tried again when something else is wanted
        z.hold(Look(fov=91), True)
        for _ in range(int(zoom.FOUGHT / 0.1) + 3):
            z.step()
            mem.t += 0.1
            mem.project()
        self.assertIn("keeps undoing", z.status)
        mem.writes.clear()
        z.step()
        self.assertEqual(mem.writes, [])

    def test_moving_a_slider_is_not_taken_for_undoing(self):
        mem, z = self.make()
        for fov in range(60, 160):
            z.hold(Look(fov=fov, distance=fov * 10), True)
            z.step()
            mem.t += 0.1
        self.assertEqual(z.status, "The view is changed.")

    def test_never_writes_to_something_else(self):
        mem, z = self.make()
        z.hold(Look(fov=90, distance=500, angle=30), True)
        z.step()
        mem.writes.clear()
        struct.pack_into("<Q", mem.heap, AT, 0)                     # the camera is gone
        struct.pack_into("<Q", mem.image, game.CAMERA_SLOT, 0)
        for _ in range(3):
            z.step()
        self.assertEqual(mem.writes, [])
        self.assertIn("not found", z.status)
        z.finish()
        self.assertEqual(mem.writes, [])
        mem, z = self.make()
        mem.put(224 + 44, 0.5)                                      # not a projection
        z.hold(Look(fov=90), True)
        z.step()
        self.assertEqual(mem.writes, [])
        with self.assertRaises(ValueError):
            z._set(bytes(512), 208, 1.0)

    def test_finds_a_replaced_camera(self):
        for slot in (game.CAMERA_SLOT, None):
            mem, z = self.make(slot=slot)
            z.hold(Look(fov=90), True)
            z.step()
            self.assertAlmostEqual(mem.fov(), 90, places=3)
            whole = mem.camera()
            struct.pack_into("<Q", mem.heap, AT, 0)
            z.step()
            mem.heap[AT:AT + zoom.SIZE] = whole
            mem.project()
            mem.t += zoom.SEARCH_AGAIN + 1
            z.step()
            z.step()
            self.assertAlmostEqual(mem.fov(), 90, places=3)

    def test_reset_after_the_app_was_killed(self):
        mem, z = self.make()
        before = mem.camera()
        z.hold(Look(150, 5000, 70), True)
        z.step()
        again = Zoom(7, lambda pid: mem, lambda pid: mem, now=lambda: mem.t)
        again.step()
        self.assertNotEqual(mem.camera(), before)
        mem.follow()
        again.hold(NORMAL, True)
        again.reset()
        again.step()
        mem.heap[AT + 488:AT + 496] = before[488:496]
        self.assertEqual(mem.camera(), before)

    def test_thread(self):
        mem = GameMemory()
        before = mem.camera()
        z = Zoom(7, lambda pid: mem, lambda pid: mem).open()
        z.hold(Look(fov=120), True)
        end = time.monotonic() + 5
        while z.status != "The view is changed." and time.monotonic() < end:
            time.sleep(0.01)
        self.assertAlmostEqual(mem.fov(), 120, places=3)
        z.close(wait=3)
        self.assertEqual(mem.camera(), before)


class InTheWorkerTest(unittest.TestCase):
    def rig(self):
        from tests.test_worker import Rig
        rig, made = Rig(), []

        class Held:
            status, resets, closed = "The view is changed.", 0, False

            def __init__(self, pid):
                self.pid, self.last = pid, None
                made.append(self)

            def hold(self, look, flying):
                self.last = look, flying

            def reset(self):
                self.resets += 1

            def close(self, wait=0.0):
                self.closed = True

        rig.worker._make_zoom = Held
        return rig, made

    def test_only_made_when_wanted_and_paused_in_the_city(self):
        rig, made = self.rig()
        rig.run(1)
        self.assertEqual(made, [])
        look = Look(fov=100, angle=80)
        rig.worker._wanted_view = lambda: look
        self.assertEqual((rig.run(0.1).view, made[0].last), ("The view is changed.", (look, True)))
        home, rig.game.map = rig.game.map, CITY
        self.assertEqual((rig.run(0.1).view, made[0].last), ("The view is changed.", (NORMAL, False)))
        rig.game.map = home
        rig.run(0.1)
        self.assertEqual(made[0].last, (look, True))
        rig.gone = True
        rig.problem = game.GameError("Waiting for the game.")
        rig.run(0.2)
        self.assertEqual(made[0].last, (look, False))               # a moment without the ship, as after a respawn
        self.assertEqual((rig.run(UNSEEN + 1).view, made[0].last), ("The view is changed.", (NORMAL, False)))
        rig.gone, rig.problem, rig.mem.pid = False, None, 8         # the game was started again
        rig.run(3)
        self.assertEqual((made[0].closed, len(made), made[1].pid, made[1].last), (True, 2, 8, (look, True)))
        rig.worker._wanted_view = lambda: NORMAL
        rig.worker.restore_view()
        rig.run(0.1)
        self.assertEqual((made[1].resets, made[1].last), (1, (NORMAL, True)))

    def test_not_with_anti_cheat(self):
        rig, made = self.rig()
        rig.worker._wanted_view = lambda: Look(fov=100)
        rig.run(0.2)
        rig.gone, rig.problem = True, game.AntiCheatActive("Off.")
        rig.run(3)
        self.assertTrue(made[0].closed)
        self.assertIsNone(rig.worker._zoom)
        self.assertEqual(len(made), 1)

    def test_a_flight_goes_on_with_it(self):
        from tests.test_flight import CANYON
        rig, made = self.rig()
        rig.worker.choose(CANYON, [CANYON])
        rig.run(0.2)
        rig.worker._wanted_view = lambda: Look(distance=5000)
        rig.worker.start()
        self.assertTrue(rig.run(90, until=lambda s: s.good).good)
        self.assertEqual(made[0].last, (Look(distance=5000), True))


if __name__ == "__main__":
    unittest.main()
