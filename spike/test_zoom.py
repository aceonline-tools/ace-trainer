"""Runs the zoom logic against a fake camera. The real client still needs a live check."""
import math
import struct
import unittest

import probe
import zoom

BASE, HEAP, CAM = 0x140000000, 0x20000000, 0x100


class FakeMem:
    def __init__(self, fov=math.radians(72), aspect=16 / 9, near=1.0, far=100000.0):
        img = bytearray(0x4000)
        img[0x1010:0x1010 + 16] = b".?AVCCamera@@\0\0\0"
        struct.pack_into("<6I", img, 0x2000, 1, 0, 0, 0x1000, 0, 0x2000)
        struct.pack_into("<Q", img, 0x3000, BASE + 0x2000)
        self.img, self.heap = bytes(img), bytearray(0x1000)
        x, y = zoom.scales(fov, aspect)
        d = far / (far - near)
        struct.pack_into("<Q", self.heap, CAM, BASE + 0x3008)
        struct.pack_into("<20f", self.heap, CAM + 208, fov, aspect, near, far,
                         x, 0, 0, 0, 0, y, 0, 0, 0, 0, d, 1, 0, 0, -near * d, 0)

    def module(self):
        return BASE, len(self.img)

    def heap_regions(self):
        yield HEAP, len(self.heap)

    def read(self, addr, size):
        start, blob = (BASE, self.img) if addr >= BASE else (HEAP, self.heap)
        return bytes(blob[addr - start:addr - start + size]).ljust(size, b"\0")

    def write(self, addr, data):
        self.heap[addr - HEAP:addr - HEAP + len(data)] = data


class ZoomTest(unittest.TestCase):
    def test_apply_then_restore_is_exact_and_touches_two_floats(self):
        mem = FakeMem()
        before = bytes(mem.heap)
        cam = zoom.Camera(mem)
        self.assertAlmostEqual(cam.current(), 72, places=3)
        self.assertTrue(cam.apply(mem.write, 100))
        self.assertAlmostEqual(cam.current(), 100, places=3)
        changed = {i // 4 * 4 - CAM for i in range(len(before)) if before[i] != mem.heap[i]}
        self.assertEqual(changed, {224, 244})
        x, y = (struct.unpack_from("<f", mem.heap, CAM + o)[0] for o in (224, 244))
        self.assertAlmostEqual(y / x, 16 / 9, places=5)       # picture is not stretched
        cam.apply(mem.write)
        self.assertAlmostEqual(cam.current(), 72, places=3)

    def test_finds_camera_that_is_already_modified(self):
        mem = FakeMem()
        zoom.Camera(mem).apply(mem.write, 120)
        cam = zoom.Camera(mem)
        cam.apply(mem.write)
        self.assertAlmostEqual(cam.current(), 72, places=3)

    def project(self, mem, x, y, z):
        m = struct.unpack_from("<16f", mem.heap, CAM + 224)
        c = [x * m[i] + y * m[4 + i] + z * m[8 + i] + m[12 + i] for i in range(4)]
        return [v / c[3] for v in c[:3]]

    def test_distance_matches_a_camera_that_is_really_further_back(self):
        mem = FakeMem()
        cam = zoom.Camera(mem)
        points = [(0, 0, 60), (30, -20, 90), (400, 250, 900), (-900, 100, 5000), (0, 0, 90000)]
        for distance in (60, 300, 1000, 5000, 100000, 1000000):
            real = [self.project(FakeMem(), x, y, z + distance - 60) for x, y, z in points]
            self.assertTrue(cam.pull_back(mem.write, distance))
            depths = []
            for p, want in zip(points, real):
                got = self.project(mem, *p)
                self.assertAlmostEqual(got[0], want[0], places=4)
                self.assertAlmostEqual(got[1], want[1], places=4)
                self.assertTrue(0 < got[2] < 1, (distance, p, got[2]))      # inside the depth range = drawn
                depths.append(got[2])
            self.assertEqual(depths, sorted(depths))
            step = self.project(mem, 0, 0, 65)[2] - self.project(mem, 0, 0, 60)[2]
            self.assertGreater(step, 2 ** -23)      # 5 units apart is still told apart by a 24-bit depth buffer
            self.assertIsNotNone(cam.lens())        # still recognised while pulled back

    def test_reset_after_full_distance_is_exact(self):
        mem = FakeMem()
        before = bytes(mem.heap)
        zoom.Camera(mem).pull_back(mem.write, zoom.MAX_DISTANCE)
        zoom.Camera(mem).pull_back(mem.write)
        self.assertEqual(before, bytes(mem.heap))

    def test_distance_fov_and_restore_together(self):
        mem = FakeMem()
        before = struct.unpack_from("<16f", mem.heap, CAM + 224)
        cam = zoom.Camera(mem)
        cam.apply(mem.write, 1000)
        self.assertAlmostEqual(cam.current(), 280, places=2)
        cam.pull_back(mem.write, 1000)
        again = zoom.Camera(mem)                    # a new run finds it and can reset it
        again.apply(mem.write)
        again.pull_back(mem.write)
        for a, b in zip(struct.unpack_from("<16f", mem.heap, CAM + 224), before):
            self.assertAlmostEqual(a, b, places=5)

    def test_no_write_when_camera_is_gone(self):
        mem = FakeMem()
        cam = zoom.Camera(mem)
        struct.pack_into("<Q", mem.heap, CAM, 0)
        self.assertFalse(cam.apply(lambda *a: self.fail("wrote to a dead object"), 100))

    def test_wrong_layout_is_refused(self):
        mem = FakeMem()
        struct.pack_into("<f", mem.heap, CAM + 224 + 44, 0.5)
        with self.assertRaises(probe.ProbeError):
            zoom.Camera(mem)


class PitchTest(unittest.TestCase):
    """Steps a copy of the flight branch of CCamera::Tick (ao-4.6 Camera.cpp) between writes."""

    def setUp(self):
        self.mem = FakeMem()
        self.ship, self.cur = [0.0, 500.0, 0.0], [0.0, 514.8, -60.0]
        for off, v in ((384, 60), (388, 14.8), (460, 60), (464, 14.8), (488, 14.8), (492, 60), (504, 1), (508, 3)):
            self.put(off, v)
        self.tick()
        self.cam = zoom.Camera(self.mem)

    def put(self, off, v):
        struct.pack_into("<f", self.mem.heap, CAM + off, v)

    def get(self, off):
        return struct.unpack_from("<f", self.mem.heap, CAM + off)[0]

    def tick(self, dt=1 / 60, speed=0.0):
        self.ship[2] += speed * dt
        d, h = self.get(460), self.get(464)
        nxt = [0, self.ship[1] + h, self.ship[2] - d]
        self.cur = [c + 3 * (n - c) * dt for c, n in zip(self.cur, nxt)]
        own_d, own_h, t = self.get(384), self.get(388), self.get(504)
        near = abs(own_d - d) <= 0.01 and abs(own_h - h) <= 0.01
        d, h = (own_d, own_h) if near else (d + (own_d - d) * dt, h + (own_h - h) * dt)
        t = min(1, t + (0.2 if near else 0.005) * dt)
        off = [c - s for c, s in zip(self.cur, self.ship)]
        length = math.dist(off, (0, 0, 0))
        eye = [s + o * min(1, 60 / length) for s, o in zip(self.ship, off)]
        at = [self.ship[0], self.ship[1], self.ship[2] + t * 10000]
        struct.pack_into("<6f", self.mem.heap, CAM + 16, *eye, *at)
        for o, v in ((460, d), (464, h), (488, h), (492, d), (504, t)):
            self.put(o, v)

    def fly(self, seconds, pitch=None, speed=0.0):
        for _ in range(int(seconds * 60)):
            if pitch is not None:
                self.assertTrue(self.cam.tilt(self.mem.write, pitch))
            self.tick(speed=speed)
        return self.cam.looking_down()

    def test_looks_down_when_still_and_when_flying(self):
        self.assertLess(self.fly(1), 5)
        for pitch, speed, slack in ((80, 0, 3), (80, 100, 10), (45, 100, 7), (88, 100, 10)):
            self.assertAlmostEqual(self.fly(5, pitch, speed), pitch, delta=slack)

    def test_restore_is_immediate_and_game_defaults_are_untouched(self):
        self.fly(3, 80)
        self.cam.untilt(self.mem.write)
        self.assertLess(self.fly(3), 5)
        self.assertAlmostEqual(self.get(460), 60, places=3)
        self.assertEqual((self.get(384), round(self.get(388), 3)), (60, 14.8))

    def test_game_recovers_by_itself_if_we_vanish(self):
        self.fly(3, 80)
        self.assertLess(self.fly(20), 5)

    def test_layout_check(self):
        self.assertIsNotNone(self.cam.rig())
        self.put(488, 99)
        self.assertIsNone(self.cam.rig())


if __name__ == "__main__":
    unittest.main()
