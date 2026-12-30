"""python -m unittest spike/test_city.py   (from the AceTrainer folder)"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import city
from acetrainer.game import GameError
from acetrainer.state import State


def state(map_id, x=800.0, z=5240.0, direction=(0.0, 0.0, 1.0)):
    return State((x, 5.0, z), direction, (0.0, 1.0, 0.0), 7245.0, 7245, map_id, 0)


class World:
    """script: time -> State, None (unreadable), or an exception for connect."""
    pid = 7

    def __init__(self, script, presses=(), stop_at=1e9):
        self.t, self.script, self.presses, self.stop_at, self.refused = 0.0, script, list(presses), stop_at, ""
        self.connects = self.closed = 0

    def connect(self, ident):
        self.connects += 1
        now = self.script(self.t)
        if isinstance(now, Exception):
            raise now
        return self, self

    def read(self):
        now = self.script(self.t)
        if isinstance(now, Exception) or now is None:
            self.refused = "the ship is not at its old place"
            return None
        return now

    def close(self):
        self.closed += 1

    def stop(self):
        return self.t >= self.stop_at

    def size(self, pid):
        return [1900, 1290]

    def pressed(self, pid):
        due = [p[1:] for p in self.presses if p[0] <= self.t]
        self.presses = [p for p in self.presses if p[0] > self.t]
        return due

    def sleep(self, seconds):
        self.t += seconds

    def go(self):
        trip, said = city.Trip(), []
        size = city.record(1, trip, self, self.connect, lambda: self.t, self.sleep, said.append)
        return trip, said, size


class CityTest(unittest.TestCase):
    def test_whole_trip(self):
        def script(t):
            if t < 5:
                return state(3003, x=100 * t)
            if t < 7:
                return GameError("Waiting")         # loading
            if t < 20:
                return state(1052, x=800 + max(0, t - 10) * 20)
            return None if t < 22 else state(3003, x=9830)
        world = World(script, [(2, "left", .1, .1), (8, "left", .48, .61), (9, "I", 0, 0), (9.5, "left", .2, .3)])
        trip, said, size = world.go()
        kinds = [e[1] for e in trip.events]
        self.assertEqual([e[2] for e in trip.events if e[1] == "map"], [3003, 1052, 3003])
        self.assertEqual([e[1:] for e in trip.events if e[1] in ("left", "I")],
                         [["left", .48, .61], ["I"], ["left", .2, .3]])     # the click outside the city is not kept
        self.assertIn("unread", kinds)
        walked = [e for e in trip.events if e[1] == "at" and 800 <= e[2] < 1100]
        self.assertGreater(len(walked), 35)
        self.assertEqual(trip.events[-1][1:3], ["at", 9830])
        self.assertLess(world.t, 27)
        self.assertEqual((size, world.closed >= 1), ([1900, 1290], True))
        self.assertTrue(any("In the city" in s for s in said))

    def test_started_in_the_city_standing_still_and_f10(self):
        world = World(lambda t: state(1051), stop_at=60)
        trip, _, _ = world.go()
        self.assertEqual([e[1] for e in trip.events], ["map", "at"])        # nothing repeated
        self.assertEqual((world.connects, world.closed), (1, 1))

    def test_going_from_one_city_map_to_the_other_is_not_the_end(self):
        world = World(lambda t: state(1051 if t < 5 else 1052), stop_at=30)
        trip, _, _ = world.go()
        self.assertGreaterEqual(world.t, 30)

    def test_never_presses_or_writes(self):
        source = Path(city.__file__).read_text("utf-8")
        for word in ("SendInput", "SetCursorPos", "keybd_event", "mouse_event", "WriteProcessMemory", "SetWindowsHook"):
            self.assertNotIn(word, source)


if __name__ == "__main__":
    unittest.main()
