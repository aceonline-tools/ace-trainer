import struct
import unittest
from unittest import mock

from acetrainer import game
from acetrainer.pad import Pad
from acetrainer.pilot import dot, unit

BASE, HEAP, SIZE, SHIP, ID_AT = 0x140000000, 0x20000000, 0x1200000, 0x100, 3256
# Position, next position, up and direction, exactly as printed by the real game on 2026-12-29.
REAL = bytes.fromhex("87faf54428393e44e117164587faf54428393e44e1171645799ff7befbde563fbe277e3e3a60a6bc59a38b3e833d76bf")


class FakeMemory:
    pid = 7

    def __init__(self, slot=None):
        self.closed, self.image, self.heap = False, bytearray(SIZE), bytearray(0x10000)
        name, col, vtable = 0x1010, 0x2000, 0x3000
        self.image[name:name + 20] = game.CLASS_NAME
        struct.pack_into("<6I", self.image, col, 1, 0, 0, name - 16, 0, col)
        struct.pack_into("<Q", self.image, vtable, BASE + col)
        if slot is not None:
            struct.pack_into("<Q", self.image, slot, HEAP + SHIP)
        struct.pack_into("<Q", self.heap, SHIP, BASE + vtable + 8)
        self.heap[SHIP + 48:SHIP + 96] = REAL
        struct.pack_into("<I", self.heap, SHIP + ID_AT, 6165)
        struct.pack_into("<if", self.heap, SHIP + ID_AT + 144, 7245, 7000.0)
        struct.pack_into("<if", self.heap, SHIP + ID_AT + 152, 9283, 8100.5)
        struct.pack_into("<H", self.heap, SHIP + ID_AT + 172, 3003)
        self.searched = False

    def module(self):
        return BASE, SIZE

    def heap_regions(self):
        self.searched = True
        yield HEAP, len(self.heap)

    def read(self, address, size):
        start, blob = (BASE, self.image) if address >= BASE else (HEAP, self.heap)
        return bytes(blob[max(0, address - start):address - start + size]).ljust(size, b"\0")

    def close(self):
        self.closed = True


class ShipTest(unittest.TestCase):
    def test_reads_the_real_bytes(self):
        s = game.Ship(FakeMemory(game.SHIP_SLOT), 6165).read()
        self.assertEqual([round(v) for v in s.pos], [1968, 761, 2401])
        self.assertEqual([round(v, 2) for v in s.dir], [-0.02, 0.27, -0.96])
        self.assertEqual((s.hp, s.hp_max, s.shield, s.map, s.phase), (7000, 7245, 8100.5, 3003, 0))

    def test_nation(self):
        mem = FakeMemory(game.SHIP_SLOT)
        # the kind of gear, the nation and the next byte, read live on 2027-01-02 on a BCU character; 4 is from the 4.6 source
        for raw, nation in (("00010202", "BCU"), ("00010404", "ANI"), ("00010101", ""), ("00000000", ""), ("0001ffff", "")):
            mem.heap[SHIP + ID_AT + 28:SHIP + ID_AT + 32] = bytes.fromhex(raw)
            self.assertEqual(game.Ship(mem, 6165).read().nation, nation, raw)
            struct.pack_into("<f", mem.heap, SHIP + ID_AT + 148, 0.0)               # dead, too

    def test_ways_of_finding(self):
        for slot, searched in ((game.SHIP_SLOT, False), (0x5000, False), (None, True)):
            mem = FakeMemory(slot)
            self.assertEqual(game.Ship(mem, 6165).address, HEAP + SHIP)
            self.assertEqual(mem.searched, searched)

    def test_wrong_id(self):
        with self.assertRaisesRegex(game.GameError, "No ship for this character ID"):
            game.Ship(FakeMemory(game.SHIP_SLOT), 999)

    def test_unusable_readings_are_not_passed_on(self):
        for at, bad in ((SHIP, bytes(8)), (SHIP + ID_AT, bytes(4)), (SHIP + 84, bytes(12)),
                        (SHIP + 48, struct.pack("<3f", float("nan"), 1, 1)), (SHIP + 48, struct.pack("<3f", 1e9, 1, 1))):
            mem = FakeMemory(game.SHIP_SLOT)
            ship = game.Ship(mem, 6165)
            mem.heap[at:at + len(bad)] = bad
            self.assertIsNone(ship.read())

    def test_fast_turns_shorten_the_up_direction(self):
        """Readings of 2026-12-30 that were refused, so that the app lost the ship."""
        for nose, up in (((0.32115766406059265, -0.20646615326404572, -0.9242454171180725),
                          (0.06630818545818329, 0.9573718309402466, -0.19082540273666382)),
                         ((0.31013330817222595, -0.32745519280433655, -0.8925191760063171),
                          (0.1015547588467598, 0.8927731513977051, -0.2922600507736206)),
                         ((-0.3852989673614502, 0.7000119090080261, 0.6012719869613647),
                          (0.3664006292819977, 0.14885932207107544, 0.06148713082075119)),
                         ((0.02572072483599186, 0.11370095610618591, -0.9931820631027222),          # these two while taking off
                          (0.009496285580098629, 0.9934821724891663, -0.11348938941955566)),
                         ((0.4079281687736511, 0.09468478709459305, -0.9080910682678223),
                          (0.027128558605909348, 0.9953901171684265, -0.09160071611404419))):
            mem = FakeMemory(game.SHIP_SLOT)
            ship = game.Ship(mem, 6165)
            struct.pack_into("<6f", mem.heap, SHIP + 72, *up, *nose)
            s = ship.read()
            self.assertAlmostEqual(sum(v * v for v in s.up), 1.0, places=5)
            self.assertAlmostEqual(sum(a * b for a, b in zip(s.up, s.dir)), 0.0, places=5)

    def test_a_character_without_direction_is_read(self):
        mem = FakeMemory(game.SHIP_SLOT)
        ship = game.Ship(mem, 6165)
        struct.pack_into("<6f", mem.heap, SHIP + 72, 0, 1, 0, 0, 0, 0)
        self.assertIsNone(ship.read())                          # flying: no such thing
        struct.pack_into("<I", mem.heap, SHIP + 216, 5)
        self.assertEqual((ship.read().dir, ship.read().phase), ((0.0, 0.0, 0.0), 5))

    def test_dead_ship_is_read_whatever_its_direction_says(self):
        for at, bad in ((SHIP + 84, bytes(12)), (SHIP + 72, struct.pack("<3f", 3, 4, 0)),
                        (SHIP + 84, struct.pack("<3f", float("nan"), 0, 0)), (SHIP + 48, struct.pack("<3f", 1e9, 1, 1))):
            mem = FakeMemory(game.SHIP_SLOT)
            ship = game.Ship(mem, 6165)
            mem.heap[at:at + len(bad)] = bad
            self.assertIsNone(ship.read())
            self.assertIn("direction", ship.refused)
            struct.pack_into("<f", mem.heap, SHIP + ID_AT + 148, 0.0)
            struct.pack_into("<I", mem.heap, SHIP + 216, 3)
            s = ship.read()
            self.assertEqual((s.hp, s.phase, s.map), (0, 3, 3003))
            self.assertTrue(all(abs(v) < 1e5 for v in (*s.pos, *s.dir, *s.up)))

    def test_an_update_of_the_game_moves_the_pointers(self):
        def memory(ship_slot, camera_slot):
            mem = FakeMemory(ship_slot)
            name, col, vtable, at = 0x4010, 0x4100, 0x4200, 0x9000
            mem.image[name:name + len(game.CAMERA_NAME)] = game.CAMERA_NAME
            struct.pack_into("<6I", mem.image, col, 1, 0, 0, name - 16, 0, col)
            struct.pack_into("<Q", mem.image, vtable, BASE + col)
            struct.pack_into("<Q", mem.heap, at, BASE + vtable + 8)
            if camera_slot:
                struct.pack_into("<Q", mem.image, camera_slot, HEAP + at)
            return mem

        def where(mem):
            return game.slot(mem, game.CAMERA_SLOT, game.CAMERA_NAME) - BASE

        self.assertEqual(where(memory(game.SHIP_SLOT, game.CAMERA_SLOT)), game.CAMERA_SLOT)
        self.assertEqual(where(memory(game.SHIP_SLOT, None)), game.CAMERA_SLOT)         # the known client, no camera now
        moved = memory(0x5000, 0x5008)
        self.assertEqual(where(moved), 0x5008)
        moved.image[0x5008:0x5010] = bytes(8)                   # gone for a while: its place stays known
        self.assertEqual(where(moved), 0x5008)
        late = memory(0x5000, None)
        self.assertEqual(where(late), game.CAMERA_SLOT)
        struct.pack_into("<Q", late.image, 0x5008, HEAP + 0x9000)
        self.assertEqual(where(late), game.CAMERA_SLOT)         # not searched for all the time
        with mock.patch.object(game.time, "monotonic", return_value=1e12):
            self.assertEqual(where(late), 0x5008)

    def test_camera(self):
        from tests.fake_city import FakeCity
        city = FakeCity()
        city.push_to_city()
        view = city.read_camera()
        for slot in (game.CAMERA_SLOT, 0x5000):         # known place, then found by class name
            mem = FakeMemory(game.SHIP_SLOT)
            name, col, vtable, at = 0x4010, 0x4100, 0x4200, 0x9000
            mem.image[name:name + len(game.CAMERA_NAME)] = game.CAMERA_NAME
            struct.pack_into("<6I", mem.image, col, 1, 0, 0, name - 16, 0, col)
            struct.pack_into("<Q", mem.image, vtable, BASE + col)
            struct.pack_into("<Q", mem.image, slot, HEAP + at)
            struct.pack_into("<Q", mem.heap, at, BASE + vtable + 8)
            struct.pack_into("<16f", mem.heap, at + 80, *view.m)
            struct.pack_into("<f", mem.heap, at + 224, view.sx)
            struct.pack_into("<f", mem.heap, at + 244, view.sy)
            if slot == game.CAMERA_SLOT:
                self.assertTrue(game.Camera(mem, quick=True).read())
            else:
                with self.assertRaises(game.GameError):
                    game.Camera(mem, quick=True)
            camera = game.Camera(mem)
            for a, b in zip(camera.read().eye(), view.eye()):
                self.assertAlmostEqual(a, b, delta=0.05)
            struct.pack_into("<f", mem.heap, at + 80, 7.0)
            self.assertIsNone(camera.read())            # half written, or something else by now
        with self.assertRaises(game.GameError):
            game.Camera(FakeMemory(game.SHIP_SLOT))

    def test_screen_and_world_fit_together(self):
        from tests.fake_city import FakeCity
        city = FakeCity()
        city.push_to_city()
        for yaw in (0, 1, 2.5, 4):
            city.yaw = yaw
            view = city.read_camera()
            self.assertTrue(view.usable())
            for x, y in ((0.5, 0.5), (0.2, 0.6), (0.8, 0.45)):
                for a, b in zip(view.project(view.on_ground(x, y, city.pos[1])), (x, y)):
                    self.assertAlmostEqual(a, b, places=4)
            self.assertIsNone(view.project([2 * e - q for e, q in zip(view.eye(), city.pos)]))       # behind it

    def test_arrows_are_where_the_game_draws_them(self):
        """The steps of RenderOutSideMonster in the 4.6 source, in world places instead of camera places."""
        from tests.fake_city import FakeCity
        city = FakeCity()
        city.push_to_city()
        eye, right, up, ahead = city._camera()
        view, seen = city.read_camera(), 0
        for off in ((900, 0, 0), (-900, 100, -50), (0, 900, 10), (-20, -900, 5), (300, 200, -800), (-5, 3, -900)):
            at = [e + sum(o * v[i] for o, v in zip(off, (right, up, ahead))) for i, e in enumerate(eye)]
            to = unit([a - e for a, e in zip(at, eye)])
            new = unit([t - dot(ahead, to) * v for t, v in zip(to, ahead)])
            wanted = view.project([e + 42 * a + 17.5 * n for e, a, n in zip(eye, ahead, new)])
            x, y, out = view.arrow(at)
            self.assertAlmostEqual(x, wanted[0], places=5)
            self.assertAlmostEqual(y, wanted[1], places=5)
            self.assertAlmostEqual(out[0], dot(new, right), places=5)       # right is right, up is up (y goes down)
            self.assertAlmostEqual(-out[1], dot(new, up), places=5)
            seen += 1
        self.assertEqual(seen, 6)
        self.assertEqual(view.arrow(city.pos), (*view.project(city.pos), None))
        self.assertIsNone(view.arrow([e - 100 * a for e, a in zip(eye, ahead)]))

    def test_the_game_is_opened_without_write_rights(self):
        import inspect
        source = inspect.getsource(game) + inspect.getsource(Pad)
        self.assertIn("OpenProcess(0x0010 | 0x0400, False, pid)", source)
        self.assertNotIn("WriteProcessMemory", source)
