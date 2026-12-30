"""Runs the flight test against a fake game. Proves the test's own logic, not the real client."""
import contextlib
import io
import math
import struct
import unittest
from unittest import mock

import fly_test
import probe
from test_probe import HEAP, ID_AT, FakeMem

SHIP, INFO = 0x100, 0x100 + ID_AT
RIGHT_FLAG = SHIP + 0x2000


class FakeGame:
    """A ship that flies by the cursor, and the mouse and keyboard that drive it."""

    def __init__(self, mouse=True, keys=True, moving=True):
        self.mem = FakeMem()
        self.mouse, self.keys, self.moving = mouse, keys, moving
        self.t, self.yaw, self.pitch, self.pos = 0.0, 0.0, 0.0, [100.0, 200.0, 300.0]
        self.rate = [0.0, 0.0]          # like the game: builds up, and stays when the cursor is centred
        self.at, self.down, self.log = (0, 0), set(), []
        self.front, self.lose_front_at, self.die_at = True, None, None
        self.esc_needed, self.write()

    esc_needed = 1

    def set_hp(self, hp):
        struct.pack_into("<f", self.mem.heap, INFO + probe.CHARACTER["hp"][0], hp)

    def write(self):
        cy = math.cos(self.pitch)
        d = (math.sin(self.yaw) * cy, math.sin(self.pitch), math.cos(self.yaw) * cy)
        up = (-math.sin(self.yaw) * d[1], cy, -math.cos(self.yaw) * d[1])
        struct.pack_into("<12f", self.mem.heap, SHIP + 48, *self.pos, *self.pos, *up, *d)
        return d

    # the same interface as WindowsPad
    def now(self):
        return self.t

    def sleep(self, seconds):
        self.t += seconds
        if self.mouse:
            for i, full in enumerate((3.8, 2.7)):       # radians per second at the screen edge
                target = self.at[i] * full
                if target:
                    rate = self.rate[i] + 2.0 * target * seconds
                    self.rate[i] = min(rate, target) if target > 0 else max(rate, target)
            self.yaw += self.rate[0] * seconds * bool(self.at[0])
            self.pitch -= self.rate[1] * seconds * bool(self.at[1])
        d, v = self.write(), (0 if not self.moving else 10 if self.keys and fly_test.KEY_S in self.down
                              else 250 if self.keys and fly_test.KEY_SPACE in self.down else 100)
        self.pos = [p + a * v * seconds for p, a in zip(self.pos, d)]
        if self.lose_front_at and self.t > self.lose_front_at:
            self.front = False
        if self.die_at and self.t > self.die_at:
            self.die_at = None
            self.set_hp(0)

    def in_front(self):
        return self.front

    def check(self, need_front=True):
        if need_front and not self.front:
            raise probe.ProbeError("The game window is not in front any more.")

    def cursor(self, x, y):
        self.at = self.placed = (x, y)

    def cursor_moved(self):
        return self.at != self.placed

    def button(self, name, press):
        (self.down.add if press else self.down.discard)(name)
        if self.keys:
            struct.pack_into("<2I", self.mem.heap, RIGHT_FLAG, "right" in self.down, "left" in self.down)

    def key(self, scan, press):
        self.log.append((scan, press))
        (self.down.add if press else self.down.discard)(scan)
        if scan == fly_test.KEY_ESC and press and self.keys:
            self.esc_needed -= 1
            if self.esc_needed == 0:
                self.set_hp(900)
                self.pos = [1100.0, 200.0, 300.0]

    def release(self):
        for what in list(self.down):
            (self.button if isinstance(what, str) else self.key)(what, False)


class FlyTest(unittest.TestCase):
    def run_quiet(self, f, *a):
        with contextlib.redirect_stdout(io.StringIO()):
            return f(*a)

    def setUp(self):
        out = contextlib.redirect_stdout(io.StringIO())     # the search explains itself; not needed here
        self.printed = out.__enter__()
        self.addCleanup(out.__exit__, None, None, None)

    def ways(self, mem, slot_at=None, pointer_at=None):
        """Finds the ship, and reports whether all of the memory had to be searched."""
        image = bytearray(mem.img)
        for at in (slot_at, pointer_at):
            if at is not None:
                struct.pack_into("<Q", image, at, HEAP + SHIP)
        mem.img = bytes(image)
        with mock.patch.object(fly_test, "SHIP_SLOT", 0x7000), \
                mock.patch.object(probe, "find_objects", wraps=probe.find_objects) as slow, \
                mock.patch.object(probe, "find_vtables", wraps=probe.find_vtables) as image_scan:
            self.assertEqual(fly_test.Ship(mem, 70123).address, HEAP + SHIP)
        return image_scan.called, slow.called

    def test_known_pointer_needs_no_search(self):
        self.assertEqual(self.ways(FakeMem(), slot_at=0x7000), (False, False))

    def test_moved_pointer_needs_only_the_exe(self):
        self.assertEqual(self.ways(FakeMem(), pointer_at=0x7100), (True, False))

    def test_no_pointer_searches_everything(self):
        self.assertEqual(self.ways(FakeMem()), (True, True))

    def test_known_place_pointing_at_a_monster_is_refused(self):
        mem = FakeMem()
        image = bytearray(mem.img)
        struct.pack_into("<Q", image, 0x7000, HEAP + 0x8000)
        mem.img = bytes(image)
        self.assertEqual(self.ways(mem), (True, True))

    def test_steering_that_works(self):
        g = FakeGame()
        r = fly_test.steer_test(fly_test.Ship(g.mem, 70123), g)
        self.assertTrue(r["mouse_left_right_works"] and r["mouse_up_down_works"] and r["keys_work"], r)
        self.assertEqual(g.down, set())

    def test_map_edge_stops_the_test(self):
        """At the edge the game moves the mouse and turns the ship by itself."""
        g = FakeGame()
        plain = g.sleep

        def sleep(seconds):
            plain(seconds)
            if g.t > 4:
                g.at = (0.25, 0)
        g.sleep = sleep
        with self.assertRaisesRegex(probe.ProbeError, "map edge"):
            fly_test.steer_test(fly_test.Ship(g.mem, 70123), g)

    def test_buttons(self):
        g = FakeGame()
        r = fly_test.buttons_test(fly_test.Ship(g.mem, 70123), g)
        self.assertEqual((r["space_works"], r["clicks_work"]), (True, True))
        self.assertEqual(r["click_flags"]["right_then_left_at"], [RIGHT_FLAG - SHIP])
        self.assertEqual(g.down, set())

    def test_ignored_buttons(self):
        g = FakeGame(keys=False)
        r = fly_test.buttons_test(fly_test.Ship(g.mem, 70123), g)
        self.assertEqual((r["space_works"], r["clicks_work"]), (False, None))

    def test_mouse_button_is_released_when_focus_is_lost(self):
        for at in (5.8, 7.8):
            g = FakeGame()
            g.lose_front_at, held = at, []
            plain = g.button
            g.button = lambda name, press: (held.append((name, press)), plain(name, press))
            with self.assertRaises(probe.ProbeError):
                fly_test.buttons_test(fly_test.Ship(g.mem, 70123), g)
            self.assertEqual((held[-1][1], g.down), (False, set()))

    def test_ignored_input_is_reported(self):
        g = FakeGame(mouse=False, keys=False)
        r = fly_test.steer_test(fly_test.Ship(g.mem, 70123), g)
        self.assertEqual((r["mouse_left_right_works"], r["mouse_up_down_works"], r["keys_work"]), (False, False, False))

    def test_stopped_ship_gives_no_false_verdict(self):
        g = FakeGame(moving=False)
        with self.assertRaisesRegex(probe.ProbeError, "Press W"):
            fly_test.steer_test(fly_test.Ship(g.mem, 70123), g)

    def test_keys_are_released_when_focus_is_lost(self):
        g = FakeGame()
        g.lose_front_at = 11.9          # while S is held
        with self.assertRaises(probe.ProbeError):
            fly_test.steer_test(fly_test.Ship(g.mem, 70123), g)
        self.assertIn((fly_test.KEY_S, True), g.log)
        self.assertEqual(g.down, set())

    def test_dying_stops_the_steering(self):
        g = FakeGame()
        g.die_at = 3
        with self.assertRaisesRegex(probe.ProbeError, "died"):
            fly_test.steer_test(fly_test.Ship(g.mem, 70123), g)

    def test_respawn(self):
        for needed in (1, 2):
            g = FakeGame()
            g.die_at, g.esc_needed = 5, needed
            r = self.run_quiet(fly_test.respawn_test, fly_test.Ship(g.mem, 70123), g)
            self.assertTrue(r["alive_again"])
            self.assertEqual(r["esc_presses"], needed)
            self.assertGreater(r["distance_to_fly_back"], 0)

    def test_respawn_gives_up(self):
        g = FakeGame(keys=False)
        g.die_at = 5
        r = self.run_quiet(fly_test.respawn_test, fly_test.Ship(g.mem, 70123), g)
        self.assertEqual((r["alive_again"], r["esc_presses"], r["distance_to_fly_back"]), (False, 4, None))

    def test_no_esc_if_already_alive(self):
        g = FakeGame()
        g.die_at = 5
        plain = g.sleep

        def sleep(seconds):
            plain(seconds)
            if seconds == 8.0:
                g.set_hp(900)           # someone revived the gear meanwhile
        g.sleep = sleep
        r = self.run_quiet(fly_test.respawn_test, fly_test.Ship(g.mem, 70123), g)
        self.assertEqual((r["alive_again"], r["esc_presses"], g.log), (True, 0, []))

    def test_tilted_monsters_do_not_hide_the_ship(self):
        mem = FakeMem()
        for i in range(3):              # up and direction not at a right angle
            struct.pack_into("<3f", mem.heap, 0x8000 + i * 0x8000 + 48 + 36, 0, 0.6, 0.8)
        self.assertEqual(fly_test.Ship(mem, 70123).read()["pos"], (100, 200, 300))

    def test_up_and_down_when_the_ship_starts_steep(self):
        """The live run on 2026-12-29 went over the top and was wrongly reported as not working."""
        for degrees in (-80, -45, 45, 70, 85, 120):
            g = FakeGame()
            g.pitch = math.radians(degrees)
            g.write()
            r = fly_test.steer_test(fly_test.Ship(g.mem, 70123), g)
            self.assertTrue(r["mouse_left_right_works"] and r["mouse_up_down_works"], (degrees, r))
            self.assertGreater(r["up"]["up"], 0)
            self.assertLess(abs(r["centre_after"]["up"]), 1)

    def test_moved_fields_stop_the_test(self):
        mem = FakeMem()
        struct.pack_into("<3f", mem.heap, SHIP + 84, 0, 0, 0)
        with self.assertRaises(fly_test.NotFound) as e:
            fly_test.Ship(mem, 70123, lambda s: None)
        self.assertEqual(len(e.exception.clues["ship_start"]), 2 * fly_test.DUMP)

    def test_unknown_character_layout_shows_what_is_there(self):
        mem = FakeMem()
        struct.pack_into("<i", mem.heap, INFO + probe.CHARACTER["hp_max"][0], -1)
        with self.assertRaises(fly_test.NotFound) as e:
            fly_test.Ship(mem, 70123)
        self.assertEqual(e.exception.clues["id_seen_at"][0]["id_at"], ID_AT)

    def test_watch(self):
        g = FakeGame()
        r = self.run_quiet(fly_test.watch, fly_test.Ship(g.mem, 70123), g)
        self.assertEqual(r["direction_matches_movement"], 1.0)

    def test_wrong_id(self):
        with self.assertRaisesRegex(probe.ProbeError, "999"):
            fly_test.Ship(FakeMem(), 999)

    def test_other_character_is_not_read(self):
        mem = FakeMem()
        ship = fly_test.Ship(mem, 70123)
        struct.pack_into("<I", mem.heap, INFO, 5)
        self.assertIsNone(ship.read())

    def test_loop_counts_as_a_full_turn(self):
        loop = []
        for i in range(37):
            p = math.radians(i * 10)
            loop.append({"t": i, "dir": (0, math.sin(p), math.cos(p)), "up": (0, math.cos(p), -math.sin(p))})
        t = fly_test.turning(loop)
        self.assertEqual((t["side"], t["up"], t["up_rate_at_end"]), (0, 360, 10))


if __name__ == "__main__":
    unittest.main()
