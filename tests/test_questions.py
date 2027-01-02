"""Questions in the middle of the game window: seeing them, and closing them with Esc."""
import unittest
from unittest import mock

from acetrainer import questions
from acetrainer.bag import ESC
from acetrainer.farm import Plan
from acetrainer.game import GameError
from acetrainer.questions import Closer, Questions
from tests.fake import FakeGame
from tests.test_farm import LANDED, FakeFarm
from tests.test_flight import CANYON, SPOT
from tests.test_shop import City
from tests.test_worker import Rig


class Reader(unittest.TestCase):
    def setUp(self):
        self.mem = City()
        for i, name in enumerate((questions.WINDOW, questions.QUESTION)):
            self.mem.vt[name] = self.mem._class(name, 0x9000 + 0x400 * i)
        self.window = self.mem.object(questions.WINDOW, 320)
        self.mem.slots[questions.WINDOW_SLOT] = self.window

    def test_the_top_one_of_either_list(self):
        look = Questions(self.mem)
        self.assertIsNone(look.open())
        first, top = (self.mem.object(questions.QUESTION, 64) for _ in range(2))
        for at in questions.LISTS:
            self.mem.vector(self.window + at, [first, top])
            self.assertEqual(look.open(), top)
            self.mem.put(self.window + at, "<3Q", 0, 0, 0)
        self.assertIsNone(look.open())

    def test_anything_else_in_the_list_is_no_question(self):
        for at in questions.LISTS:
            self.mem.vector(self.window + at, [self.mem.parts[0]])
        self.assertIsNone(Questions(self.mem).open())

    def test_the_end_of_the_game(self):
        look, one = Questions(self.mem), self.mem.object(questions.QUESTION, 128)
        for kind in (0, 45, questions.QUIT):
            self.mem.put(one + questions.KIND, "<i", kind)
            self.assertEqual(look.leaving(one), kind == questions.QUIT)

    def test_refuses_an_unknown_client(self):
        self.mem.slots[questions.WINDOW_SLOT] = self.mem.parts[0]
        with self.assertRaises(GameError):
            Questions(self.mem)


QUITTING = 0x9999


class Asking:
    """Mixed into a fake game: questions come up, Esc closes the top one, and with none it opens the settings."""

    def __init__(self, **more):
        super().__init__(**more)
        self.asked, self.settings, self.ignores, self.passes_on = [], False, 0, False

    def tap(self, key):
        super().tap(key)
        if key == ESC:
            if self.ignores:
                self.ignores -= 1
            elif self.asked and not self.passes_on:
                self.asked.pop()
            else:
                self.settings = not self.settings

    # as Questions
    def open(self):
        return self.asked[-1] if self.asked else None

    def covered(self):
        return self.settings

    def leaving(self, question):
        return question == QUITTING


class Game(Asking, FakeGame):
    pass


class Farming(Asking, FakeFarm):
    open = None         # there it says whether the bag is open

    def _frame(self):
        if self.asked and self.buttons:
            self.fired_at_question += 1
        super()._frame()
    fired_at_question = 0


class CloserTest(unittest.TestCase):
    def setUp(self):
        self.game, self.notes = Game(), []
        self.closer = Closer(self.notes.append)

    def run_for(self, seconds):
        ways = []
        for _ in range(round(seconds / 0.05)):
            ways.append(self.closer.step(self.game, self.game, self.game.t))
            self.game.run(0.05)
        return ways

    def test_no_key_without_a_question(self):
        self.assertFalse(any(self.run_for(5)))
        self.assertEqual(self.game.pressed, [])

    def test_closes_each_with_one_press(self):
        for _ in range(3):
            self.game.asked.append(0x1000)
            self.assertTrue(self.run_for(2)[0])
            self.assertFalse(self.run_for(3)[-1])
        self.assertEqual((self.game.pressed, self.closer.closed, self.game.settings), ([ESC] * 3, 3, False))
        self.assertEqual(len(self.notes), 1)        # a summons comes many times

    def test_the_player_quits_the_game(self):
        self.game.asked.append(QUITTING)
        self.assertTrue(all(self.run_for(10)))
        self.assertEqual((self.game.pressed, self.game.beeps), ([], 0))

    def test_two_at_once(self):
        self.game.asked += [0x1000, 0x2000]
        self.run_for(4)
        self.assertEqual((self.game.pressed, self.game.asked, self.game.settings), ([ESC] * 2, [], False))

    def test_a_press_that_was_missed(self):
        self.game.asked, self.game.ignores = [0x1000], 1
        self.run_for(4)
        self.assertEqual((self.game.pressed, self.game.asked), ([ESC] * 2, []))

    def test_gone_by_itself_just_before_the_press(self):
        """Then Esc opens the settings, and a second one closes them."""
        self.game.asked = [0x1000]
        while not self.game.pressed:
            tap, self.game.tap = self.game.tap, lambda key: (self.game.asked.clear(), Game.tap(self.game, key))
            self.closer.step(self.game, self.game, self.game.t)
            self.game.tap = tap
            self.game.run(0.05)
        self.assertTrue(self.game.settings)
        self.run_for(3)
        self.assertEqual((self.game.pressed, self.game.settings), ([ESC] * 2, False))

    def test_one_that_stays_does_not_hold_everything_up(self):
        self.game.asked, self.game.ignores = [0x1000], 99
        self.assertFalse(self.run_for(20)[-1])
        self.assertEqual((len(self.game.pressed), self.game.beeps), (questions.TRIES, 1))
        self.game.asked, self.game.ignores = [], 0
        self.run_for(1)
        self.game.asked = [0x1000]                  # the next one is closed again
        self.run_for(2)
        self.assertEqual(self.game.asked, [])

    def test_one_that_passes_esc_on(self):
        """As the supply panel does. The settings must not stay open."""
        self.game.asked, self.game.passes_on = [0x1000], True
        self.assertFalse(self.run_for(20)[-1])
        self.assertEqual((self.game.pressed, self.game.settings, self.game.beeps), ([ESC] * 2, False, 1))

    def test_with_the_bag_open_behind_it(self):
        """As for a question with a text field, where the first press only leaves the field."""
        self.game.asked, self.game.ignores, self.game.covered = [0x1000], 1, lambda: True
        self.run_for(4)
        self.assertEqual((self.game.pressed, self.game.asked, self.game.beeps), ([ESC] * 2, [], 0))

    def test_not_while_another_program_is_in_front(self):
        self.game.asked, self.game.front, self.game.can_bring = [0x1000], False, False
        self.assertFalse(any(self.run_for(3)))
        self.assertEqual(self.game.pressed, [])


class InTraining(unittest.TestCase):
    def rig(self, fake, **game):
        rig = Rig(fake, **game)
        rig.worker._make_questions = lambda mem: rig.look
        rig.look = type("Look", (), {"open": lambda s: Asking.open(rig.game), "covered": lambda s: rig.game.settings,
                                 "leaving": lambda s, top: Asking.leaving(rig.game, top)})()
        rig.worker.choose(CANYON, [CANYON])
        return rig

    def test_while_farming(self):
        rig = self.rig(Farming, pos=SPOT)
        rig.worker._make_bag = lambda mem, address: rig.game
        rig.worker._make_zoom = lambda pid: mock.Mock(pid=7, status="The view is changed.")
        rig.worker.farm(Plan())
        rig.run(0.1)
        rig.worker.start()
        rig.run(60, until=lambda s: rig.game.phase == LANDED and "left" in rig.game.buttons)
        self.assertIn("left", rig.game.buttons)
        for _ in range(5):
            rig.game.asked.append(0x1000)
            rig.run(0.1)
            rig.game.fired_at_question = 0
            self.assertEqual(rig.worker.status.text, "Closing a question of the game.")
            rig.run(1)
            self.assertEqual((rig.game.asked, rig.game.settings, rig.game.fired_at_question), ([], False, 0))
            rig.run(5, until=lambda s: "left" in rig.game.buttons)
            self.assertIn("left", rig.game.buttons)
        self.assertEqual(rig.worker.status.mode, "farming")

    def test_while_flying(self):
        rig = self.rig(Game, pos=CANYON.points[0])
        rig.run(0.1)
        rig.worker.start()
        rig.run(3)
        self.assertEqual(rig.worker.status.mode, "flying")
        rig.game.asked.append(0x1000)
        rig.run(1)
        self.assertEqual((rig.worker.status.mode, rig.game.asked, rig.game.settings), ("flying", [], False))

    def test_left_alone_while_the_player_plays(self):
        rig = self.rig(Game)
        rig.game.asked.append(0x1000)
        rig.run(5)
        self.assertEqual((rig.game.pressed, rig.game.asked), ([], [0x1000]))

    def test_goes_on_without_what_sees_them(self):
        rig = self.rig(Game, pos=CANYON.points[0])
        rig.worker._make_questions = lambda mem: 1 / 0
        rig.run(0.1)
        rig.worker.start()
        rig.run(25)
        self.assertEqual(rig.worker.status.mode, "flying")
        self.assertEqual(sum(what.startswith("questions:") for _, what in rig.worker.log), 1)
