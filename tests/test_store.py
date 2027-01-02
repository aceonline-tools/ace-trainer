"""The warehouse window, its question and the SPI, read from memory laid out like the live client's; and typing an amount."""
import struct
import unittest

from acetrainer import bag, shop, store
from acetrainer.bag import ESC, Bag
from acetrainer.game import GameError
from acetrainer.questions import KIND, LISTS, QUESTION, QUIT, WINDOW, WINDOW_SLOT
from acetrainer.shop import Shops
from acetrainer.store import ENTER, FEE, KEEP, Deposit, Store, Vault
from tests.fake_city import BAG_AT, FakeCity
from tests.test_bag import FRAME, MAIN, SHIP
from tests.test_city import VaultOf
from tests.test_shop import City


class Warehouse(City):
    """The warehouse is open on the fourth tab, and nothing is asked."""

    def __init__(self):
        super().__init__()
        for i, name in enumerate((WINDOW, QUESTION, shop.BOX, store.STORE, store.IMAGE)):
            self.vt[name] = self._class(name, 0x9000 + 0x400 * i)
        self.put(MAIN + bag.MAIN_FRAME, "<Q", FRAME)
        self.put(FRAME + bag.SPI, "<i", 271_764_188)
        self.messages, self.window, self.back = (self.object(n, size) for n, size in (
            (WINDOW, 320), (store.STORE, 1024), (store.IMAGE, 128)))
        self.slots[WINDOW_SLOT] = self.messages
        self.slots.pop(bag.MAIN_SLOT)                           # the bag's one; it leads to the shops as well
        self.put(MAIN + 32, "<Q", self.at[shop.FRAMES])
        self.put(self.window + store.STORE_SPI, "<i", 999_999_970)
        self.put(self.window + store.STORE_BACK, "<Q", self.back)
        self.put(self.window + store.STORE_DONE, "<i", 1)
        self.put(self.window + store.STORE_TAB, "<i", 3)
        self.put(self.back + store.IMAGE_AT, "<2f", 570, 127)
        self.at[shop.WARP] = self.window
        self.open()
        self.record = struct.unpack("<Q", self.read(self.at[shop.CITY] + shop.OPEN, 8))[0]

    def numbered(self, number):
        """The open building is this one."""
        self.put(self.record, "<I", number)
        return self

    def ask(self, text, kind=store.ASKED):
        question, field = self.object(QUESTION, 2048), self.object(shop.BOX, 1024)
        self.put(question + KIND, "<i", kind)
        self.put(question + store.FIELD, "<Q", field)
        raw = text.encode()
        if len(raw) < 16:
            self.put(field + shop.TEXT, "<16s2Q", raw, len(raw), 15)
        else:
            far = self.room(32)
            self.put(far, f"<{len(raw)}s", raw)
            self.put(field + shop.TEXT, "<Q8x2Q", far, len(raw), 31)
        self.vector(self.messages + LISTS[0], [question])


class ReadingTest(unittest.TestCase):
    def setUp(self):
        self.mem = Warehouse()
        self.bag = Bag(self.mem, SHIP)

    def vault(self):
        return Vault(Shops(self.mem), self.bag)

    def test_spi_in_the_bag(self):
        self.assertEqual(self.bag.spi(), 271_764_188)
        self.mem.put(MAIN + bag.MAIN_FRAME, "<Q", MAIN)
        with self.assertRaises(GameError):
            self.bag.spi()

    def test_the_open_tab(self):
        vault = self.vault()
        self.assertIsNone(vault.store())                        # the warp shop is open
        for number in store.STORES:
            self.mem.numbered(number)
            self.assertEqual(vault.store(), Store(3, 999_999_970, True, (570, 127)))

    def test_another_layout_is_refused(self):
        for at, value in ((store.STORE_SPI, -1), (store.STORE_SPI, 2_000_000_001), (store.STORE_DONE, 7), (store.STORE_TAB, 99)):
            mem = self.mem = Warehouse().numbered(9007)
            self.bag = Bag(mem, SHIP)
            mem.put(mem.window + at, "<i", value)
            with self.assertRaises(GameError):
                self.vault().store()

    def test_what_is_typed(self):
        vault = self.vault()
        self.assertIsNone(vault.asked())
        for text in ("1", "", "1899999970", "12345678901234567"):
            self.mem.ask(text)
            self.assertEqual(vault.asked(), text)

    def test_another_question_is_never_answered(self):
        self.mem.ask("1", kind=44)
        with self.assertRaises(GameError):
            self.vault().asked()
        self.assertEqual(self.vault().other(), 44)
        self.mem.ask("1")
        self.assertIsNone(self.vault().other())


class DepositTest(unittest.TestCase):
    def setUp(self):
        self.game, self.notes = FakeCity(), []
        self.game.rebuilt()
        self.game.map, self.game.window = self.game.city, "store"

    def put_in(self, spi, stores=(0, 0, 0, 0), seconds=120, each=lambda: None):
        self.game.spi, self.game.stores = spi, list(stores)
        job = Deposit(VaultOf(self.game), self.game.t, self.notes.append)
        for _ in range(round(seconds / 0.05)):
            each()
            result = job.step(self.game, self.game.t)
            if result:
                return job, result
            self.game.run(0.05)
        self.fail("takes too long")

    def test_what_stays(self):
        job, result = self.put_in(1_900_000_000)
        self.assertEqual((result, job.moved, self.game.spi, self.game.window), ("done", 1_850_000_000 - FEE, KEEP, None))

    def test_a_summons_is_in_the_way(self):
        """Seen live on 2027-01-02. It is closed with Esc, never answered, whenever it comes before the amount is told."""
        for after in (0, 1.5, 3.0, 3.6):
            with self.subTest(after):
                self.setUp()
                began, shown = self.game.t, []

                def each():
                    if not shown and self.game.t - began >= after:
                        shown.append(1)
                        self.game.question = 7
                job, result = self.put_in(1_900_000_000, each=each)
                self.assertEqual((result, self.game.spi, self.game.question), ("done", KEEP, None))
                self.assertEqual(self.notes.count("closed another question of the game, kind 7"), 1)

    def test_a_question_that_stays(self):
        self.game.question, self.game.sticks = 7, True
        with self.assertRaisesRegex(GameError, "something else"):
            self.put_in(1_900_000_000)
        self.assertLess(self.game.pressed.count(ESC), 6)

    def test_the_countdown_to_the_end_of_the_game_is_left_alone(self):
        self.game.question = QUIT
        with self.assertRaises(GameError):
            self.put_in(1_900_000_000)
        self.assertEqual(self.game.pressed.count(ESC), 0)

    def test_nothing_to_put_in(self):
        for spi, stores in ((KEEP, [0] * 4), (1_900_000_000, [2_000_000_000] * 4)):
            self.game.window = "store"
            job, result = self.put_in(spi, stores)
            self.assertEqual((result, job.moved, self.game.spi, self.game.pressed.count(ENTER)), ("done", 0, spi, 0))

    def test_not_told_twice(self):
        self.game.broken = 1
        job, result = self.put_in(1_900_000_000)
        self.assertEqual((result, job.told, self.game.pressed.count(ENTER)), ("failed", True, 1))

    def test_the_player_types_too(self):
        """Something else in the field is taken out again before Enter."""
        typed = []

        def meddle():
            if self.game.amount == "18" and not typed:
                typed.append(1)
                self.game.amount = "1877"
        job, result = self.put_in(1_900_000_000, each=meddle)
        self.assertEqual((result, self.game.stores[0]), ("done", 1_850_000_000 - FEE))

    def test_the_window_closes_meanwhile(self):
        def close():
            if self.game.amount == "18":
                self.game.window = self.game.amount = None
        with self.assertRaises(GameError):
            self.put_in(1_900_000_000, each=close)
        self.assertNotIn(ENTER, self.game.pressed)

    def test_no_enter_into_the_chat(self):
        """The question goes away just before Enter: it is asked for again."""
        gone = []

        def leave():
            if self.game.amount == "1849999970" and not gone:
                gone.append(1)
                self.game.amount = None
        job, result = self.put_in(1_900_000_000, each=leave)
        self.assertEqual((result, self.game.spi, self.game.pressed.count(ENTER)), ("done", KEEP, 1))


if __name__ == "__main__":
    unittest.main()
