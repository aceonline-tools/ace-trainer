import math
import queue
import random
import unittest
from unittest import mock

from acetrainer.game import GameError
from acetrainer import lookout
from acetrainer.pad import on_popup
from acetrainer.route import Route, distance_to_segment
from acetrainer.shop import CONFIRM, POINTS
from acetrainer.streets import WAYS, Streets, Trip, fits, flat
from acetrainer.trip import CODES, TripRecorder, without_card
from tests.fake_city import (CARD_AT, CARD_OFFER, CITY, END, ENTRY, FLOORS, HIGH, LOW, NPC, SLOT, TICK, TRAINING, WINDOW,
                             FakeCity, floor)
from tests.test_worker import Rig

WAY = [(909, 5236), (921, 5290), (928, 5350), (935, 5420), (975, 5520), (1075, 5530), (1175, 5545), (1212, 5575),
       (1214.3, 5627)]
SPOT = (4000.0, 900.0, 7000.0)
ROUTE = Route("training", TRAINING, [(800, 1000, 9440), (1500, 1000, 8600), (2500, 950, 7800), SPOT])


class CityRig(Rig):
    """The whole app against the fake city. hand_* is the player."""
    reads_shops = True

    def __init__(self, **city):
        super().__init__()
        self.game, self.found, self.watching = FakeCity(**city), [], False
        w = self.worker
        w._make_pad, w._hotkeys, w._now = lambda pid: self.game, self.game.hotkeys, lambda: self.game.t
        w._make_camera, w._make_watcher = lambda mem: self, self._watch
        w._make_bag, w._make_shops = lambda mem, ship: self, self._shops
        w.ways = {}
        w.choose(ROUTE, [ROUTE])
        self.run(0.2)

    # the camera is read through read(), like the ship, so give each its own object
    def connect(self, ident):
        memory, _ = super().connect(ident)
        rig = self

        class Ship:
            refused, address = "", 0x5000

            def read(self):
                return None if rig.gone else rig.game.state()
        return memory, Ship()

    def read(self):
        return self.game.read_camera()

    def items(self):
        return self.game.read_items()

    def window(self):
        return self.game.read_window()

    def _shops(self, mem):
        if not self.reads_shops:
            raise GameError("The shops are not at their known place.")
        return self.game

    def _watch(self, pad):
        rig, self.watching = self, True

        class Watcher:
            def take(self):
                out, rig.found = rig.found, []
                return out

            def close(self):
                rig.watching = False
        return Watcher()

    def hand_click(self, x, y, wait=0.6):
        self.found.append((self.game.t, "left", x, y))
        self.game.by_hand = True
        self.game.click(x, y)
        self.game.by_hand = False
        self.run(wait)

    def hand_key(self, name, wait=0.6):
        self.found.append((self.game.t, name, 0.5, 0.5))
        self.game.tap(CODES[name])
        self.run(wait)

    def hand_double(self, x, y):
        self.hand_click(x, y, 0.15)
        self.hand_click(x, y, 0.8)

    def hand_walk(self, way=WAY):
        for x, z in way:
            for _ in range(20):
                if math.hypot(self.game.pos[0] - x, self.game.pos[2] - z) < 3:
                    break
                length = math.hypot(x - self.game.pos[0], z - self.game.pos[2])
                part = min(1.0, 70 / length)
                gx, gz = (a + (b - a) * part for a, b in ((self.game.pos[0], x), (self.game.pos[2], z)))
                spot = self.game.read_camera().project((gx, floor(gx, gz, self.game.floors), gz))
                if not spot or not (0.05 < spot[0] < 0.95 and 0.05 < spot[1] < 0.95):
                    spot = (0.5, 0.95) if not spot or spot[1] > 0.5 else (min(0.95, max(0.05, spot[0])), 0.4)
                self.hand_click(*spot, 0.7)

    def hand_npc(self):
        self.run(0.5)
        self.hand_click(*self.game.read_camera().project((NPC[0], HIGH + 11, NPC[1])), 1.2)
        assert self.game.window == "npc", "the player did not hit the NPC"

    def hand_card_first(self, way=WAY, card=True):
        """Card right after the supply panel, then the walk."""
        self.game.push_to_city()
        self.run(1)
        self.press("trip")
        self.hand_click(*TICK, 1.0)
        if card:
            self.hand_key("I", 1.0)
            self.hand_double(*SLOT)
            self.hand_key("Esc", 1.0)
        else:
            self.game.card_ends = self.game.t + 900
        self.hand_walk(way)
        self.hand_npc()
        self.hand_double(*ENTRY)
        return self.worker.toured.get_nowait()

    def hand_trip(self, way=WAY):
        """The trip as the player did it live, with the first look at the NPC without a card."""
        self.game.push_to_city()
        self.run(1)
        assert self.press("trip").mode == "learning", self.worker.status
        self.hand_click(*TICK, 1.0)
        self.hand_walk(way)
        self.hand_npc()
        self.hand_key("Esc", 1.0)
        self.hand_key("I", 1.0)
        self.hand_double(*SLOT)
        self.hand_key("Esc", 1.0)
        self.hand_npc()
        self.hand_double(*ENTRY)
        return self.worker.toured.get_nowait()


_recorded = {}


def recorded(**city):
    """A rig with one trip recorded and access cards on."""
    if "trip" not in _recorded:
        _recorded["trip"] = CityRig().hand_trip()
    rig = CityRig(**city)
    rig.worker.know([_recorded["trip"]])
    return rig


class PopupTest(unittest.TestCase):
    def test_where_the_message_is(self):
        for size in ((1008, 729), (1366, 768), (1600, 900), (1920, 1080), (2560, 1440)):
            for x, y in ((size[0] - 250, 281), (size[0] - 31, 252), (size[0] - 355, 235)):     # its button, its x, its corner
                self.assertTrue(on_popup((x / size[0], y / size[1]), size), (size, x, y))
            self.assertFalse(on_popup((0.5, 0.35), size))
            self.assertFalse(on_popup((0.8, 0.65), size))


class CityTest(unittest.TestCase):
    shops = True                                # False: they cannot be read, so the recorded clicks are repeated

    def setUp(self):
        self.addCleanup(setattr, CityRig, "reads_shops", CityRig.reads_shops)
        CityRig.reads_shops = self.shops

    def goes_back(self, rig, seconds=120):
        s = rig.run(seconds, until=lambda s: s.mode == "flying")
        self.assertIsNone(rig.game.went)
        self.assertEqual((s.mode, rig.game.map), ("flying", TRAINING), (s.text, list(rig.worker.log)[-6:], rig.game.log[-6:]))
        return s

    def push(self, rig):
        rig.game.push_to_city()
        return rig

    def test_recording_the_trip(self):
        rig = CityRig()
        trip = rig.hand_trip()
        self.assertEqual((trip.city, trip.window), (CITY, WINDOW))
        self.assertEqual([a[1] for a in trip.arrival], ["left"])
        self.assertEqual([a[1] for a in trip.npc],
                         ["I", "left", "left", "Esc", "left", "left", "left"])        # the first look at the NPC is left out
        self.assertEqual([bool(a[4]) for a in trip.npc], [False, False, False, False, True, False, False])
        self.assertLess(flat(trip.way[-1], END), 8)
        self.assertEqual((rig.worker.status.mode, rig.worker.status.good, rig.watching), ("idle", True, False))
        self.assertEqual([a[1] for a in without_card(trip.npc)], ["left", "left", "left"])

    def test_card_before_the_walk(self):
        first = CityRig().hand_card_first()
        self.assertEqual([(a[1], a[4]) for a in first.arrival],
                         [("left", None), ("I", None), ("left", None), ("left", None), ("Esc", None)])
        old = Trip(first.city, first.window, first.way,             # as version 0.6 saved it
                   [(*a[:4], (1, 2, 3, 4, 5, 6)) if i == 2 else a for i, a in enumerate(first.arrival)], first.npc)
        for trip in (first, old):
            for arrival in ((851, 5249, -173), (1250, 5420, 0), (800, 5200, 90)):
                rig = CityRig(arrivals=[arrival])
                rig.worker.know([trip])
                rig.worker._set(going_back=True)
                self.goes_back(self.push(rig))
                self.assertEqual(rig.game.cards, 4)

    def test_the_card_always_comes_before_the_walk(self):
        rig = recorded()                                        # recorded with the card used at the NPC
        rig.worker._set(going_back=True)
        self.goes_back(self.push(rig))
        windows = [w for _, w, *_ in rig.game.log]
        self.assertEqual(windows[:3], ["bag", "bag", None])     # and the supply panel is not clicked, but Enter is pressed
        self.assertEqual((windows[-3:], windows.count("bag")), (["npc"] * 3 if self.shops else [None, "npc", "npc"], 2))

    def test_the_bag_does_not_open_at_first(self):
        for deaf in (1, 9):                                     # 9: not before the walk at all, then it works at the NPC
            with self.subTest(deaf):
                rig = recorded()
                rig.worker._set(going_back=True)
                real, keys = rig.game.tap, []

                def tap(key):
                    if key == CODES["I"] and rig.game.pos[2] < 5500:
                        keys.append(key)
                        if len(keys) <= deaf:
                            return
                    real(key)
                rig.game.tap = tap
                self.goes_back(self.push(rig), 200)
                self.assertEqual(rig.game.cards, 4)

    def test_supply_panel_comes_late(self):
        rig = recorded()
        rig.worker._set(going_back=True)
        real, lost = rig.game.tap, []

        def tap(key):
            if key == CODES["Enter"] and not lost:              # still loading: it is lost
                return lost.append(key)
            real(key)
        rig.game.tap = tap
        self.goes_back(self.push(rig), 300)
        self.assertEqual((rig.game.cards, len(lost)), (4, 1))

    def test_no_supply_panel_so_enter_opens_the_chat(self):
        rig = recorded()
        rig.worker._set(going_back=True)
        self.push(rig)
        rig.game.window = None
        self.goes_back(rig)
        self.assertEqual(rig.game.cards, 4)

    def test_enter_pressed_by_hand_in_the_recording(self):
        rig = CityRig()
        rig.hand_click = lambda x, y, wait=0.6: (rig.hand_key("Enter", wait) if (x, y) == TICK
                                                 else CityRig.hand_click(rig, x, y, wait))
        trip = rig.hand_card_first()
        self.assertEqual([a[1] for a in trip.arrival], ["Enter", "I", "left", "left", "Esc"])
        rig = CityRig()
        rig.worker.know([trip])
        rig.worker._set(going_back=True)
        self.goes_back(self.push(rig))
        self.assertEqual(rig.game.cards, 4)

    def test_a_walk_without_a_card_is_only_a_way(self):
        rig = CityRig(arrivals=[(1250, 5420, 0)])
        way = rig.hand_card_first([(1240, 5480), (1212, 5570), (1214.3, 5627)], card=False)
        self.assertEqual((way.arrival[1:], rig.worker.status.good), ([], True))
        rig = recorded(arrivals=[(1250, 5420, 0)])
        rig.worker.know([recorded().worker._orders.queue[-1][1][0], way])
        rig.worker._set(going_back=True)
        self.goes_back(self.push(rig))
        self.assertEqual(rig.game.cards, 4)

    def test_time_runs_out_and_it_goes_back_and_flies(self):
        rig = recorded()
        rig.worker._set(going_back=True)
        self.push(rig)
        s = rig.run(8)
        self.assertEqual((s.mode, rig.game.log), ("city", []))              # still time to cancel
        self.goes_back(rig)
        s = rig.run(60, until=lambda s: s.good)
        self.assertIn("small circle", s.text)
        self.assertEqual((rig.game.cards, s.cards), (4, 4))

    def test_a_whole_evening(self):
        rig = recorded(arrivals=[(851, 5249, -173), (800, 5200, 40), (1240, 5450, 170)])
        rig.game.fill([113, 137, 154])          # wherever they are
        rig.game.card_ends = 100
        rig.worker._set(going_back=True)
        for left in (2, 1, 0):
            rig.run(120, until=lambda s: s.mode == "city")
            self.goes_back(rig)
            self.assertEqual((rig.game.cards, rig.run(3).cards), (left, left))
            rig.run(60, until=lambda s: s.good)
            rig.game.card_ends = rig.game.t + 20
        rig.run(60)
        self.assertEqual((rig.worker.status.mode, rig.game.map, rig.game.other_used), ("idle", CITY, 0))

    def test_arrives_anywhere_and_any_way_round(self):
        for x, z in ((790, 5195), (950, 5255), (925, 5330), (900, 5420), (1250, 5420), (1100, 5555), (1200, 5600),
                     (1214, 5626)):
            for heading in (0, 90, 180, 270):
                with self.subTest((x, z, heading)):
                    rig = recorded(arrivals=[(x, z, heading)])
                    rig.worker._set(going_back=True)
                    self.goes_back(self.push(rig))

    def test_two_trips_joined(self):
        rig = CityRig(arrivals=[(1250, 5420, 0)])
        other = rig.hand_trip([(1240, 5480), (1212, 5570), (1214.3, 5627)])
        first = recorded().worker._orders.queue[-1][1][0]
        for trips in ([first, other], [other, first]):
            streets = Streets(trips)
            for start in ((909, LOW, 5236), (1250, HIGH, 5430)):
                way = streets.way_from(start)
                self.assertLess(flat(way[0], start), 12)
                self.assertLess(flat(way[-1], END), 8)
                self.assertTrue(all(flat(a, b) <= 10.01 for a, b in zip(way, way[1:])))

    def test_streets_do_not_join_different_levels(self):
        low = Trip(CITY, WINDOW, [(0, 0, 0), (100, 0, 0)], [], [(0, "Esc", 0, 0, None)])
        high = Trip(CITY, WINDOW, [(50, 60, -50), (50, 60, 50)], [], [(0, "Esc", 0, 0, None)])
        streets = Streets([low, high])
        self.assertEqual(streets.way_from((48, 0, 0))[0][1], 60)            # the low street does not lead there
        self.assertEqual(len(streets.left), 21)

    def test_player_in_the_way_of_a_click(self):
        rig = recorded()
        rig.worker._set(going_back=True)
        real, r = rig.game._click_world, random.Random(2)

        def shaky(x, y):                        # every third click in the world hits something else
            if r.random() > 0.33:
                real(x, y)
        rig.game._click_world = shaky
        self.goes_back(self.push(rig), 200)

    def test_walking_click_opens_the_npc_window(self):
        rig = recorded(arrivals=[(1201, 5637, 198)])
        rig.worker._set(going_back=True)
        self.goes_back(self.push(rig))

    def test_bumped_or_camera_turned_on_the_way(self):
        rig = recorded()
        rig.worker._set(going_back=True)
        self.push(rig)
        for turn in (1.0, -2.0, 3.0):
            rig.run(12 if turn == 1.0 else 1.5)
            rig.game.yaw += turn
        self.goes_back(rig)

    def test_missed_menu_tries_again(self):
        rig = recorded()
        rig.worker._set(going_back=True)
        real, failed = rig.game.click, []

        def click(x, y):
            if rig.game.window == "npc" and not failed:
                if rig.game.card_ends > rig.game.t:
                    failed.append(1)
                    rig.game.window = None      # the window closed by itself
            real(x, y)
        rig.game.click = click
        self.goes_back(self.push(rig), 200)
        self.assertEqual((rig.game.cards, len(failed)), (4, 1))

    def test_no_cards_left_stops_and_beeps(self):
        rig = recorded(cards=0)
        rig.worker._set(going_back=True)
        self.push(rig)
        s = rig.run(5)
        self.assertEqual((s.mode, s.good, s.going_back, rig.game.map), ("idle", False, False, CITY))
        self.assertIn("no access card", s.text)
        clicks = len(rig.game.log)
        self.assertEqual((rig.game.beeps, clicks), (1, 0))
        rig.run(60)
        self.assertEqual(len(rig.game.log), clicks)             # and leaves it alone after that

    def test_last_card_is_not_clicked_twice(self):
        rig = recorded(cards=1)
        rig.worker._set(going_back=True)
        real, failed = rig.game.click, []

        def click(x, y):
            if rig.game.window == "npc" and rig.game.card_ends > rig.game.t and not failed:
                failed.append(1)
                rig.game.window = None
            real(x, y)
        rig.game.click = click
        self.goes_back(self.push(rig), 200)
        self.assertEqual((rig.game.cards, rig.game.other_used, rig.run(3).cards), (0, 0, 0))

    def test_behind_a_wall_it_gives_up_and_says_where(self):
        rig = recorded(arrivals=[(700, 5100, 0)])
        rig.game.floors = FLOORS + [(690, 710, 5090, 5110)]
        rig.worker._set(going_back=True)
        self.push(rig)
        s = rig.run(400, until=lambda s: s.mode == "idle")
        self.assertEqual((s.mode, s.good), ("idle", False))
        self.assertIn("Record a trip from there", s.text)

    def test_f10_in_every_step(self):
        for seconds in (3, 10.8, 14, 20, 23, 25):
            with self.subTest(seconds):
                rig = recorded()
                rig.worker._set(going_back=True)
                self.push(rig)
                self.assertEqual(rig.run(seconds).mode, "city")
                s = rig.press("stop")
                self.assertEqual((s.mode, s.going_back), ("idle", False))
                clicks = len(rig.game.log)
                rig.run(30)
                self.assertEqual(len(rig.game.log), clicks)

    def test_reasons_not_to_start(self):
        rig = CityRig()
        rig.worker._set(going_back=True)
        self.push(rig)
        s = rig.run(30)
        self.assertEqual((s.mode, s.good, rig.game.log), ("idle", False, []))
        self.assertIn("No trip is recorded", s.text)

        rig = recorded()
        rig.game.window_size = (1920, 1080)
        rig.worker._set(going_back=True)
        s = self.push(rig).run(30)
        if self.shops:                                          # the size only matters for recorded places
            self.assertIsNone(s.good)
        else:
            self.assertEqual((s.mode, s.good, rig.game.log), ("idle", False, []))
            self.assertIn("another size", s.text)

        rig = recorded()                                        # not switched on
        s = self.push(rig).run(30)
        self.assertEqual((s.mode, rig.game.log), ("idle", []))

    def test_game_not_in_front_waits(self):
        rig = recorded()
        rig.worker._set(going_back=True)
        self.push(rig)
        rig.run(15)
        rig.game.front, clicks = False, len(rig.game.log)
        rig.run(100)
        self.assertEqual((rig.worker.status.mode, len(rig.game.log)), ("city", clicks))
        rig.game.front = True
        self.goes_back(rig)

    def test_camera_cannot_be_read(self):
        rig = recorded()
        rig.worker._set(going_back=True)
        rig.worker._make_camera = lambda mem: (_ for _ in ()).throw(GameError("The game's camera was not found."))
        self.push(rig)
        s = rig.run(60, until=lambda s: s.mode == "idle")
        self.assertEqual((s.mode, s.good, rig.game.log), ("idle", False, []))
        self.assertIn("camera", s.text)
        rig = CityRig()
        rig.worker._make_camera = lambda mem: (_ for _ in ()).throw(GameError("The game's camera was not found."))
        with self.assertRaises(queue.Empty):
            rig.hand_trip()
        self.assertIn("camera", rig.worker.status.text)

    def test_time_runs_out_on_the_flight_or_while_dead(self):
        rig = recorded()
        rig.worker.plan(3, True)
        rig.worker.start()
        self.assertEqual(rig.run(2).mode, "flying")
        self.goes_back(self.push(rig))
        rig = recorded()
        rig.worker._set(going_back=True, watching=True)
        rig.worker._limit = 3
        rig.game.hp = 0.0
        self.assertEqual(rig.run(3).mode, "respawning")
        rig.game.hp = 900.0
        self.goes_back(self.push(rig))

    def test_every_map_change_with_the_ship_gone_for_a_while(self):
        rig = recorded()
        rig.worker.plan(3, True)
        rig.worker.start()
        self.assertEqual(rig.run(2).mode, "flying")
        rig.gone = True
        rig.game.push_to_city()
        rig.run(4)
        rig.gone = False
        rig.run(60, until=lambda s: rig.game.map == TRAINING)
        rig.gone = True                                         # loading the training map
        rig.run(4)
        rig.gone = False
        self.goes_back(rig)
        rig.run(1)
        rig.gone = True                                         # and once more on the flight
        rig.run(0.1)
        rig.gone = False
        s = rig.run(90, until=lambda s: s.good)
        self.assertIn("small circle", s.text)
        self.assertEqual((s.cards, rig.game.cards, s.watching), (4, 4, True))

    def test_start_in_the_city(self):
        rig = recorded()
        self.push(rig)
        rig.run(2)
        s = rig.press("start")                                  # no cards planned
        self.assertEqual((s.mode, s.watching, s.good), ("idle", False, False))
        self.assertIn("access cards are off", s.text)
        rig.worker.plan(3, True)
        self.assertEqual(rig.press("start").mode, "city")
        self.goes_back(rig)
        self.assertEqual(rig.run(3).cards, 4)

    def test_pushed_to_the_city_without_cards_ends_training(self):
        rig = recorded(cards=0)
        rig.worker.plan(3, True)
        rig.press("start")
        beeps = rig.game.beeps
        s = self.push(rig).run(20)
        self.assertEqual((s.mode, s.watching, s.good, rig.game.log), ("idle", False, False, []))
        self.assertIn("no access card", s.text)
        self.assertGreater(rig.game.beeps, beeps)

    def test_a_walking_click_opens_the_shop_too_early(self):
        """Seen live on 2026-12-30: the shop was open, the app thought it was still walking and closed it, again and again."""
        for away in (8, 12, 18):
            with self.subTest(away):
                rig = recorded()
                rig.worker._set(going_back=True)
                game, real = rig.game, rig.game._frame

                def frame():
                    real()
                    if game.inside() and game.goal and flat(game.pos, END) < away:
                        game.goal, game.window = None, "npc"
                game._frame = frame
                self.goes_back(self.push(rig), 60)
                self.assertEqual((game.menus, len([k for k in game.pressed if k == CODES["Esc"]])), (0, 1))     # the bag

    def test_the_shop_answers_late_or_misses_the_double_click(self):
        """It tries again from where it stands, and does not walk away and back."""
        for late, unheard, most in ((0.8, 0, 6), (1.8, 0, 6), (0, 1, 15), (0, 2, 25), (3.0, 0, 25)):
            with self.subTest((late, unheard)):
                rig = recorded()
                rig.worker._set(going_back=True)
                self.push(rig)
                rig.game.answer, rig.game.unheard = late, unheard
                rig.run(60, until=lambda s: s.text.startswith("At the NPC"))
                began, walked = rig.game.t, len(rig.worker._job.trace)
                rig.run(200, until=lambda s: rig.game.map == TRAINING)
                self.assertEqual(rig.game.map, TRAINING)
                self.assertLess(rig.game.t - began, most)
                self.assertEqual(rig.game.menus, 0)
                if late < 2:
                    self.assertEqual(len(rig.worker._job.trace), walked)

    def test_the_settings_are_open_or_nothing_works_for_a_while(self):
        for name in ("settings", "dead"):
            with self.subTest(name):
                rig = recorded()
                rig.worker._set(going_back=True)
                self.push(rig)
                rig.run(60, until=lambda s: s.text.startswith("Walking"))
                rig.run(1)
                real, until = rig.game._click_world, rig.game.t + 25
                if name == "settings":                          # the player pressed F9
                    rig.game.window, rig.game.goal = "menu", None
                else:                                           # and here Esc opens them
                    rig.game.goal = None
                    rig.game._click_world = lambda x, y: real(x, y) if rig.game.t > until else None
                self.goes_back(rig, 200)
                self.assertLessEqual(rig.game.menus, name == "dead")

    def test_the_camera_is_close_on_arrival(self):
        """The game sets it back each time. Whatever wheel and mouse do, it gets there; if they work, without trouble."""
        for name, city in (("normal", {}), ("wheel the other way", {"wheel_way": -1}), ("fast", {"drag_gain": -1.5}),
                           ("slow", {"drag_gain": 0.08}), ("neither works", {"wheel_way": 0, "drag_gain": 0})):
            for arrival in ((950, 5255, 0), (1250, 5420, 90), (900, 5420, 180)):
                with self.subTest((name, arrival)):
                    rig = recorded(arrivals=[arrival])
                    rig.worker._set(going_back=True)
                    rig.game.near = 0.2 if name == "normal" else 0.35
                    for key, value in city.items():
                        setattr(rig.game, key, value)
                    self.goes_back(self.push(rig), 200)
                    if name != "neither works":
                        self.assertLess(len(rig.worker.walk), 20)
                        self.assertFalse([w for _, w in rig.worker.log if "do nothing" in w or "blocked" in w])
                        self.assertGreater(len(rig.game.drags), 0)
                    self.assertLessEqual(max(map(abs, rig.game.drags)), 240)

    def test_it_walks_and_clicks_with_the_camera_above(self):
        """Without shops to read, the camera goes back to the recorded view for the NPC."""
        for gain in (0.57, -0.57, 0.1, 2.0):                    # whichever way and however fast the mouse tilts it
            with self.subTest(gain):
                rig = recorded()
                rig.worker._set(going_back=True)
                game, real, seen = rig.game, rig.game._click_world, []
                game.tilt_gain = gain

                def click(x, y):
                    seen.append((rig.worker.status.text[:7], game.pitch))
                    real(x, y)
                game._click_world = click
                self.goes_back(self.push(rig))
                walking = [p for text, p in seen if text == "Walking"]
                self.assertGreater(len(walking), 5)
                self.assertGreater(min(walking), 73)
                if self.shops:
                    self.assertGreater(seen[-1][1], 73)
                else:
                    self.assertAlmostEqual(seen[-1][1], 34, delta=11)

    def test_the_camera_does_not_tilt(self):
        rig = recorded()
        rig.worker._set(going_back=True)
        rig.game.tilt_gain = 0
        self.goes_back(self.push(rig))
        self.assertEqual(len([w for _, w in rig.worker.log if "does not turn up and down" in w]), 1)
        self.assertFalse([w for _, w in rig.worker.log if "miss" in w])

    def test_nothing_can_be_clicked_from_above(self):
        """For example under a roof: then it walks with the view it has on arrival."""
        rig = recorded()
        rig.worker._set(going_back=True)
        game, real = rig.game, rig.game._click_world
        game._click_world = lambda x, y: real(x, y) if game.pitch < 60 else None
        self.goes_back(self.push(rig), 200)

    def test_things_beside_the_way(self):
        """Obstacles hide the ground from the side, not from above: fewer clicks do nothing than with the plain view."""
        def dead_clicks():
            count = 0
            for seed in range(24):
                r = random.Random(seed)
                rig = recorded(arrivals=[r.choice([(851, 5249, -173), (800, 5200, 40), (1240, 5450, 170), (925, 5330, 0)])])
                rig.worker._set(going_back=True)
                rig.game.near, blocks = 0.3, []                 # the camera on arrival is close, as in the game
                while len(blocks) < 25:
                    x, z, radius = r.uniform(790, 1260), r.uniform(5190, 5560), r.uniform(3, 10)
                    away = min(distance_to_segment((x, 0, z), (a[0], 0, a[1]), (b[0], 0, b[1]))[0] for a, b in zip(WAY, WAY[1:]))
                    if floor(x, z) and radius + 5 < away < radius + 14 \
                            and all(math.hypot(x - a[0], z - a[1]) > radius + 12 for a in rig.game.arrivals):
                        blocks.append((x, z, radius, r.uniform(20, 45)))
                rig.game.blocks = blocks
                self.push(rig).run(15)
                trace = rig.worker._job.trace
                rig.run(200, until=lambda s: s.mode != "city" or rig.game.map == TRAINING)
                count += sum(row[-3] > 0 for row in trace)
            return count
        above = dead_clicks()
        with mock.patch.object(lookout, "STEEP", 34.0):
            plain = dead_clicks()
        self.assertLess(above * 1.3, plain, (above, plain))

    def test_the_camera_is_turned_to_the_npc(self):
        if self.shops:
            self.skipTest("the shop is clicked from any side")
        rig = recorded()
        rig.worker._set(going_back=True)
        self.push(rig)
        rig.run(60, until=lambda s: s.text.startswith("At the NPC"))
        rig.game.yaw += 1.2
        walked = len(rig.worker._job.trace)
        self.goes_back(rig)
        self.assertTrue([w for _, w in rig.worker.log if "turning the camera" in w])
        self.assertEqual(len(rig.worker.walk), walked)          # without walking away and back

    def test_the_character_loses_its_direction(self):
        """Seen live on 2026-12-30: it is invisible then, but the NPC still works."""
        rig = recorded()
        rig.worker._set(going_back=True)
        self.push(rig)
        rig.run(60, until=lambda s: s.text.startswith("At the NPC"))
        rig.game.lost, rig.game.goal = True, None
        self.goes_back(rig, 200)
        rig = recorded()                                        # and on the way there
        rig.worker._set(going_back=True)
        self.push(rig)
        rig.run(60, until=lambda s: s.text.startswith("Walking"))
        rig.run(1)
        rig.game.lost, rig.game.goal = True, None
        s = rig.run(200, until=lambda s: s.mode == "idle")
        self.assertEqual((s.mode, s.good), ("idle", False))
        self.assertIn("invisible", s.text)

    def test_it_never_turns_straight_back(self):
        """Each time the map does not open it goes back a little and returns, which is a turn straight back."""
        for arrival in ((851, 5249, -173), (1250, 5420, 0), (800, 5200, 90)):
            rig = recorded(arrivals=[arrival])
            rig.worker._set(going_back=True)
            rig.game.fragile = 2
            rig.game._use = lambda cell: None                   # no card works, so the map never opens
            self.push(rig)
            s = rig.run(300, until=lambda s: s.mode == "idle")
            self.assertIn("in 3 tries", s.text)
            log = [w for _, w in rig.worker.log]
            self.assertFalse([w for w in log if "lost the character" in w or "differently" in w], log)
            self.assertGreater(len(rig.worker.walk), 5)

    def test_the_jump_to_the_other_map_is_not_a_walk(self):
        rig = recorded()
        rig.worker._set(going_back=True)
        real, late = rig.game.state, []

        def state():                                            # the place changes before the map number
            s = real()
            if s.map == TRAINING and rig.game.visits and len(late) < 6:
                late.append(s)
                return s._replace(map=CITY, phase=5)
            return s
        rig.game.state = state
        self.goes_back(self.push(rig))
        self.assertFalse([w for _, w in rig.worker.log if "miss" in w])

    def test_recordings_that_are_no_use(self):
        rig = CityRig()
        self.assertIn("in the city", rig.press("trip").text)    # on the training map
        rig.game.push_to_city()
        rig.run(1)
        rig.press("trip")
        rig.hand_click(*TICK)
        self.assertIn("not saved", rig.press("trip").text)
        rig.press("trip")
        rig.game.map = TRAINING                                 # left without the NPC
        s = rig.run(1)
        self.assertEqual((s.mode, s.good, rig.worker.toured.empty()), ("idle", False, True))

    def test_the_real_trip(self):
        """The trip recorded live on 2026-12-29, without a camera, which was not read then."""
        recorder = TripRecorder(WINDOW)
        real = [line.split() for line in REAL.strip().splitlines()]
        places = [(float(t), *map(float, rest)) for t, kind, *rest in real if kind == "at"]
        for t, kind, *rest in real:
            if kind in ("left", "right"):
                recorder.press(float(t), kind, *map(float, rest))
            elif kind in ("I", "Esc"):
                recorder.press(float(t), kind, 0.5, 0.5)
        from acetrainer.state import State
        t, trip = 6.0, None
        while trip is None:
            x, y, z = [p for p in places if p[0] <= t + 1e-6 or p is places[0]][-1][1:4]
            trip = recorder.add(State((x, y, z), (0, 0, 1), (0, 1, 0), 1, 1, CITY if t < 32.9 else TRAINING, 0), t)
            t += 0.05
        self.assertEqual([a[1] for a in trip.arrival], ["left"])
        self.assertEqual([a[1] for a in trip.npc],
                         ["left", "Esc", "I", "left", "left", "Esc", "left", "left", "left"])
        self.assertAlmostEqual(trip.npc[4][0], 0.14, delta=0.011)            # the double click stays one
        self.assertLess(flat(trip.way[-1], (1214, 374, 5624)), 3)


class RecordedClicksTest(CityTest):
    shops = False


class WarpShopTest(unittest.TestCase):
    """What only works when the game says what is under the cursor and what is in the list."""

    def rig(self, **city):
        rig = recorded(**city)
        rig.worker._set(going_back=True)
        rig.game.push_to_city()
        return rig

    def goes(self, rig, seconds=60):
        s = rig.run(seconds, until=lambda s: s.mode == "flying")
        self.assertEqual((s.mode, rig.game.went, rig.game.menus), ("flying", None, 0), (s.text, list(rig.worker.log)[-8:]))
        return [text for _, text in rig.worker.log]

    def stops(self, rig, text, seconds=200):
        s = rig.run(seconds, until=lambda s: s.mode == "idle")
        self.assertEqual((s.good, rig.game.went, rig.game.map), (False, None, CITY))
        self.assertIn(text, s.text)

    def test_other_window_sizes(self):
        for size in ((1920, 1080), (1008, 1041), (800, 600)):
            with self.subTest(size):
                rig = self.rig()
                rig.game.window_size = size
                self.goes(rig)

    def test_the_map_is_anywhere_in_the_list(self):
        for at in (0, 7, 8, 20, 27):
            for first in (0, 12, 20):
                with self.subTest((at, first)):
                    rig = self.rig()
                    maps = [m for m in rig.game.maps_there if m[0] != TRAINING]
                    maps.insert(at, (TRAINING, "Another name", 1))
                    rig.game.maps_there, rig.game.first = maps, first
                    log = self.goes(rig)
                    self.assertFalse([t for t in log if "miss" in t or "again" in t])

    def test_the_map_is_not_in_the_list(self):
        rig = self.rig()
        rig.game.maps_there = [m for m in rig.game.maps_there if m[0] != TRAINING]
        self.stops(rig, f"does not go to map {TRAINING}")

    def test_the_list_does_not_take_a_click(self):
        """The double click comes only once the entry is shown as chosen."""
        rig = self.rig()
        rig.game.asleep = 2
        self.goes(rig)
        rig = self.rig()
        rig.game.asleep = 10 ** 6
        self.stops(rig, "Could not enter", 300)

    def test_the_list_changes_before_the_double_click(self):
        rig = self.rig()
        real, done = rig.game.click, []

        def click(x, y, *more):
            real(x, y, *more)
            if rig.game.window == "npc" and rig.game.chosen == 1 and not done:
                done.append(rig.game.maps_there.insert(0, (5, "New", 1)))
        rig.game.click = click
        self.goes(rig)
        self.assertEqual(len(done), 1)

    def test_another_shop_beside_the_npc(self):
        """Nearer to the end of the way, so it is tried first, and closed again."""
        rig = self.rig()
        rig.game.stalls = [(1200, 5630)]
        self.assertTrue([t for t in self.goes(rig) if "is not the warp shop" in t])

    def test_another_shop_opens_on_the_way(self):
        rig = self.rig()
        rig.run(60, until=lambda s: s.text.startswith("Walking"))
        rig.run(1)
        rig.game.window, rig.game.goal = "stall", None
        self.assertTrue([t for t in self.goes(rig) if "opened on the way" in t])

    def test_the_shop_cannot_be_pointed_at(self):
        """The game never tells what is under the cursor: the recorded clicks still work."""
        rig = self.rig()
        rig.game.pointed = lambda: None
        self.assertTrue([t for t in self.goes(rig, 200) if "recorded clicks" in t])
        rig = self.rig()
        rig.game.window_size = (1920, 1080)
        rig.game.pointed = lambda: None
        self.stops(rig, "another size")

    def test_the_shops_cannot_be_read_any_more(self):
        for text in ("Walking", "At the NPC"):
            with self.subTest(text):
                rig = self.rig()
                rig.run(60, until=lambda s: s.text.startswith(text))
                rig.game.shops_work = False
                self.assertEqual(len([t for t in self.goes(rig, 200) if "recorded clicks" in t]), 1)


class BuyTest(unittest.TestCase):
    """No access card in the bag, but SP Points."""

    def rig(self, points=5, cards=0, arrivals=((851, 5249, -173),), buy=True):
        rig = recorded(cards=cards, arrivals=arrivals)
        rig.game.with_points(points)
        rig.worker.plan(3, True, buy)
        self.assertEqual(rig.press("start").mode, "flying", rig.worker.status)
        rig.run(3)
        rig.game.push_to_city()
        return rig

    def notes(self, rig):
        return [what for _, what in rig.worker.log]

    def back(self, rig, seconds=300):
        s = rig.run(seconds, until=lambda s: rig.game.map == TRAINING)
        self.assertEqual(rig.game.map, TRAINING, (s.text, self.notes(rig)[-8:], rig.game.pos))
        self.assertEqual(rig.run(2).mode, "flying")
        return s

    def stops(self, rig, text, seconds=300):
        s = rig.run(seconds, until=lambda s: s.mode == "idle" and not s.watching)
        self.assertIn(text, s.text, self.notes(rig)[-8:])
        self.assertEqual((s.mode, rig.game.map), ("idle", CITY))
        self.assertGreater(rig.game.beeps, 0)
        return s

    def test_buys_one_and_goes_back(self):
        rig = self.rig()
        self.back(rig)
        g = rig.game
        self.assertEqual((g.sent, g.points, g.cards, g.other_used, g.menus), (1, 3, 0, 0, 0))
        self.assertFalse([n for n in self.notes(rig) if "miss" in n or "cursor" in n])
        self.assertTrue(rig.worker.status.watching)
        rig.run(3)
        self.assertEqual((rig.worker.status.points, rig.worker.status.cards), (3, 0))

    def test_until_the_points_are_gone(self):
        rig = self.rig()
        for left in (3, 1):
            self.back(rig)
            self.assertEqual(rig.game.points, left)
            rig.run(3)
            rig.game.push_to_city()
        self.stops(rig, "1 SP Points are too few", 30)
        self.assertEqual((rig.game.sent, rig.game.points), (2, 1))

    def test_it_buys_before_it_walks(self):
        for heading in (-173, 60):
            rig = self.rig(arrivals=[(925, 5330, heading)])
            rig.run(60, until=lambda s: rig.game.sent)
            self.assertEqual((rig.game.sent, rig.game.pos[0], rig.game.pos[2]), (1, 925, 5330))

    def test_a_card_in_the_bag_is_used_first(self):
        rig = self.rig(cards=2)
        self.back(rig)
        self.assertEqual((rig.game.sent, rig.game.cards, rig.game.points), (0, 1, 5))

    def test_only_if_wanted(self):
        rig = self.rig(buy=False)
        self.stops(rig, "there is no access card in the bag, so", 30)
        self.assertEqual((rig.game.sent, rig.game.points), (0, 5))

    def test_too_few_points_do_not_even_open_the_shop(self):
        for points in (0, 1):
            rig = self.rig(points=points)
            self.stops(rig, f"{points} SP Points are too few", 30)
            self.assertEqual(rig.game.sent, 0)

    def test_start_in_the_city(self):
        rig = recorded(cards=0)
        rig.game.with_points(4).push_to_city()
        rig.run(3)
        rig.worker.plan(3, True)
        self.assertIn("no access card in the bag", rig.press("start").text)
        rig.worker.plan(3, True, True)
        self.assertEqual(rig.press("start").mode, "city")
        self.back(rig)
        self.assertEqual((rig.game.sent, rig.game.points), (1, 2))

    def test_another_price_is_not_paid(self):
        for price in (((POINTS, 3),), ((POINTS, 2), (7000681, 5)), ((7000681, 2),), ()):
            with self.subTest(price):
                rig = self.rig()
                rig.game.card = CARD_OFFER._replace(price=price)
                self.stops(rig, "no longer costs 2 SP Points")
                self.assertEqual((rig.game.sent, rig.game.picked), (0, -1))
        rig = self.rig()
        rig.game.card = CARD_OFFER._replace(count=5)
        self.stops(rig, "no longer costs 2 SP Points")

    def test_the_price_changes_at_the_last_moment(self):
        rig = self.rig()
        rig.run(300, until=lambda s: rig.game.asking)
        rig.game.card = CARD_OFFER._replace(price=((POINTS, 4),))
        self.stops(rig, "no longer costs 2 SP Points")
        self.assertEqual(rig.game.sent, 0)

    def test_not_sold_any_more(self):
        rig = self.rig()
        rig.game.card = None
        self.stops(rig, "does not sell")

    def test_whatever_the_player_left_in_the_window(self):
        for left in (dict(text="auto"), dict(text="ato"), dict(text="auto", group=10), dict(group=15, picked=230), dict(group=16),
                     dict(picked=CARD_AT), dict(picked=CARD_AT, group=10, text="t")):
            with self.subTest(left):
                rig = self.rig()
                vars(rig.game).update(left)
                self.back(rig)
                self.assertEqual((rig.game.sent, rig.game.points, rig.game.menus), (1, 3, 0))

    def test_more_than_one_or_something_else_is_asked(self):
        for changed in (dict(many=3), dict(many=0), dict(picked=7)):
            with self.subTest(changed):
                rig = self.rig()
                rig.run(300, until=lambda s: rig.game.asking)
                vars(rig.game).update(changed)
                self.back(rig)
                self.assertEqual((rig.game.sent, rig.game.points), (1, 3))

    def test_clicks_that_do_nothing(self):
        for deaf in (1, 2, 3):
            with self.subTest(deaf):
                rig = self.rig()
                rig.game.deaf = deaf
                self.back(rig)
                self.assertEqual((rig.game.sent, rig.game.points), (1, 3))

    def test_the_shop_opens_late_or_never(self):
        for shut in (1, 2, 4):
            with self.subTest(shut):
                rig = self.rig()
                rig.game.shut = shut
                self.back(rig)
                self.assertEqual((rig.game.sent, rig.game.points), (1, 3))
        rig = self.rig()
        rig.game.shut = 99
        self.stops(rig, "Could not buy an access card in 3 tries")

    def test_the_window_stands_elsewhere(self):
        """Then the game says that something else is under the cursor, and nothing is clicked."""
        rig = self.rig()
        rig.game.text, rig.game.aside = "auto", 300
        self.stops(rig, "Could not buy an access card in 3 tries")
        self.assertEqual((rig.game.sent, rig.game.picked, rig.game.window), (0, -1, None))

    def test_other_window_sizes(self):
        for size in ((1600, 900), (1920, 1017), (1008, 729)):
            with self.subTest(size):
                rig = self.rig()
                rig.game.window_size = size
                self.back(rig)
                self.assertEqual((rig.game.sent, rig.game.points), (1, 3))

    def test_yes_is_only_clicked_if_the_game_has_it_under_the_cursor(self):
        rig = self.rig()
        real = rig.game.hub

        def hub():
            found = real()
            return found and found._replace(under=0 if found.under == CONFIRM else found.under)
        rig.game.hub = hub
        self.stops(rig, "Could not buy an access card in 3 tries")
        self.assertEqual((rig.game.sent, rig.game.points), (0, 5))

    def test_never_bought_twice(self):
        """The game was told to buy, but the card does not come, or only late."""
        rig = self.rig()
        rig.game.delay = 6
        self.back(rig)
        self.assertEqual((rig.game.sent, rig.game.points), (1, 3))
        rig = self.rig()
        rig.game.delay = None
        self.stops(rig, "Look at it before you start again")
        self.assertEqual(rig.game.sent, 1)

    def test_another_program_in_front_meanwhile(self):
        rig = self.rig()
        rig.run(300, until=lambda s: rig.game.asking)
        rig.game.front = False
        rig.run(20)
        self.assertEqual(rig.game.sent, 0)
        rig.game.front = True
        self.back(rig)
        self.assertEqual((rig.game.sent, rig.game.points), (1, 3))

    def test_the_shop_cannot_be_read(self):
        rig = self.rig()
        rig.game.shops_work = False
        self.stops(rig, "No access card was bought")
        rig = self.rig()
        rig.run(300, until=lambda s: rig.game.sent)
        rig.game.delay, rig.game.arrives, rig.game.shops_work = None, None, False
        self.stops(rig, "Look at it before you start again")

    def test_end_stops_it(self):
        rig = self.rig()
        rig.run(300, until=lambda s: rig.game.window == "hub")
        self.assertEqual(rig.press("stop").mode, "idle")
        rig.run(20)
        self.assertEqual((rig.game.sent, rig.game.points), (0, 5))


class RebuiltCityTest(unittest.TestCase):
    """The cities since the update of 2026-12-30, without a recorded trip."""

    def rig(self, city, cards=2, points=0, buy=False):
        rig = CityRig(cards=cards)
        rig.worker.ways = WAYS
        rig.game.rebuilt(city)
        if points:
            rig.game.with_points(points)
        rig.worker.plan(9, True, buy)
        self.assertEqual(rig.press("start").mode, "flying", rig.worker.status)
        rig.run(3)
        return rig

    def back(self, rig):
        rig.game.push_to_city()
        s = rig.run(200, until=lambda s: rig.game.map == TRAINING)
        self.assertEqual(rig.game.map, TRAINING, (s.text, [what for _, what in rig.worker.log][-8:], rig.game.pos))
        self.assertEqual(rig.run(2).mode, "flying")
        rig.run(3)

    def test_goes_back_from_each_place_of_arrival(self):
        for city in (1051, 1052):
            with self.subTest(city):
                rig = self.rig(city, cards=3)
                for left in (2, 1, 0):
                    self.back(rig)
                    self.assertEqual((rig.game.cards, rig.game.menus), (left, 0))

    def test_buys_a_card_in_both(self):
        for city in (1051, 1052):
            with self.subTest(city):
                rig = self.rig(city, cards=0, points=5, buy=True)
                self.back(rig)
                self.assertEqual((rig.game.sent, rig.game.points), (1, 3))

    def test_a_trip_of_the_old_city_is_told_apart(self):
        recorded()
        old = _recorded["trip"]
        self.assertFalse(fits(old))
        self.assertTrue(fits(old, {}))
        self.assertTrue(fits(Trip(1051, old.window, [(1350, 374, 5100), (1440, 374, 5230)], [], old.npc)))

    def test_unreadable_shops_without_a_trip(self):
        rig = self.rig(1051)
        rig.game.shops_work = False
        rig.game.push_to_city()
        s = rig.run(200, until=lambda s: s.mode == "idle" and not s.watching)
        self.assertIn("no trip is recorded for this city", s.text)


REAL = """
6.01 at 851.0 307.0 5269.0
9.45 left 0.4792 0.5802
11.96 right 0.5317 0.4444
14.98 left 0.7063 0.3251
15.04 at 856.4 303.4 5265.7
15.15 at 867.7 303.4 5258.6
15.25 at 878.4 303.4 5252.0
15.36 at 889.7 303.4 5244.9
15.47 at 900.5 303.4 5238.3
15.58 at 908.6 303.4 5233.2
15.9 left 0.1994 0.6351
15.91 at 909.1 303.4 5235.6
16.02 at 911.7 303.4 5248.5
16.13 at 914.2 303.4 5261.1
16.23 at 916.8 308.8 5274.2
16.34 at 918.3 312.2 5281.4
22.59 left 0.3552 0.4499
22.67 at 1212.3 373.7 5597.0
22.78 at 1213.3 373.7 5610.2
22.89 at 1214.3 373.7 5623.9
23.5 left 0.4157 0.4705
26.45 Esc
27.95 I
29.09 left 0.38 0.786
29.23 left 0.38 0.786
29.97 Esc
31.84 left 0.4028 0.4733
32.68 left 0.4534 0.476
32.84 left 0.4534 0.476
"""

if __name__ == "__main__":
    unittest.main()
