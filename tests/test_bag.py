"""Reading the bag from memory laid out like the live client's, and using a card in whatever cell it is."""
import struct
import time
import unittest

from acetrainer import bag
from acetrainer.bag import FIRST, Bag, Item, Window, card_worn, cards_in, clean, wp_in
from acetrainer.game import GameError
from acetrainer.trip import CODES
from tests.fake_city import CARD, CITY, TRAINING
from tests.test_city import ready
from tests.test_game import BASE, HEAP, FakeMemory

# read live on 2026-12-29
WORN = "1f000000000000003a191a01000000002f269700000000005099ed65000000000000000000000000920f00000000000000010000000000000100" \
       "00000000000007000000"
IN_BAG = "17000000000000003396d70000000000cef36a000000000040c47665000000000000000000000000920f0000000000000000000000000000e900" \
         "00000000000073000000"
RAW_CARD = "Veì VaÌo Map Cho Pheìp Auto (3 Tiêìng)".encode("cp1252")
SHIP, STORE, MAIN, FRAME, WINDOW, BAR = (HEAP + 0x1000 * n for n in (0, 1, 2, 3, 4, 5))


class Client(FakeMemory):
    """A ship, its store with two maps, and the bag window."""

    def __init__(self, linked=True, store_at=bag.SHIP_STORE):
        super().__init__()
        self.free = HEAP + 0x6000
        self.vt = {n: self._class(n, 0x5000 + 0x400 * i) for i, n in enumerate(
            (bag.STORE, bag.ITEM, bag.WINDOW, bag.MAIN, bag.FRAME, bag.BAR))}
        for at, name in ((STORE, bag.STORE), (WINDOW, bag.WINDOW), (BAR, bag.BAR), (MAIN, bag.MAIN), (FRAME, bag.FRAME)):
            self.put(at, "<Q", self.vt[name])
        self.put(SHIP + store_at, "<Q", STORE)
        self.put(WINDOW + 0x120, "<Q", BAR)
        if linked:
            struct.pack_into("<Q", self.image, bag.MAIN_SLOT % len(self.image), MAIN)
            self.put(MAIN + 0x300, "<Q", FRAME)
            self.put(FRAME + 0x40, "<Q", WINDOW)
        self.place(317, 207, 7, 0)
        self.nodes = {at: [] for at in bag.MAPS}
        for at in bag.MAPS:
            self.head(at)

    def read(self, address, size):
        if address == BASE + bag.MAIN_SLOT:         # the fake exe is smaller than the real one
            return bytes(self.image[bag.MAIN_SLOT % len(self.image):][:size])
        return super().read(address, size)

    def _class(self, name, at):
        info, col, vtable = at, at + 0x100, at + 0x200
        self.image[info + 16:info + 16 + len(name)] = name
        struct.pack_into("<6I", self.image, col, 1, 0, 0, info, 0, col)
        struct.pack_into("<Q", self.image, vtable - 8, BASE + col)
        return BASE + vtable

    def put(self, address, layout, *values):
        struct.pack_into(layout, self.heap, address - HEAP, *values)

    def room(self, size):
        self.free += size
        return self.free - size

    def head(self, at):
        head = self.room(64)
        self.put(head, "<3Q", head, head, head)
        self.heap[head - HEAP + 25] = 1
        self.put(STORE + at, "<2Q", head, 0)

    def add(self, raw, name=b"Pin", at=56, cell=None, uid=None, number=None):
        info, item, node = self.room(256), self.room(128), self.room(64)
        self.heap[info - HEAP + 24:info - HEAP + 24 + len(name)] = name
        blob = bytearray(struct.pack("<Q", self.vt[bag.ITEM]) + bytes.fromhex(raw))
        struct.pack_into("<Q", blob, 32, info)
        for place, layout, value in ((16, "<Q", uid), (24, "<I", number), (72, "<i", cell)):
            if value is not None:
                struct.pack_into(layout, blob, place, value)
        self.heap[item - HEAP:item - HEAP + len(blob)] = blob
        head = struct.unpack("<Q", self.read(STORE + at, 8))[0]
        self.put(node, "<3Q", head, head, head)
        self.put(node + 32, "<2Q", uid or 0, item)
        last = self.nodes[at][-1] if self.nodes[at] else None
        self.put(last + 16 if last else head + 8, "<Q", node)
        self.nodes[at].append(node)
        self.put(STORE + at + 8, "<Q", len(self.nodes[at]))
        return item

    def place(self, x, y, rows, step, shown=1):
        self.put(WINDOW + 88, "<3i", shown, x, y)
        self.put(BAR + 104, "<2f", x + 350, y + 286)
        self.put(BAR + 128, "<i", rows)
        self.put(BAR + 140, "<i", step)


class ReadingTest(unittest.TestCase):
    def test_the_real_bytes(self):
        client = Client()
        client.add(WORN, "Pin Nãng Lýõòng XL".encode("cp1252"))
        client.add(IN_BAG, "\\rHôòp\\r Ðaòn".encode("cp1252"))
        client.add(IN_BAG, RAW_CARD, at=72, cell=149, uid=99, number=9965201)
        client.add(IN_BAG, at=72)                               # in both maps: the same one
        worn, box, card = Bag(client, SHIP).items()
        self.assertEqual((worn.uid, worn.number, worn.cell, worn.worn, worn.count), (0x11A193A, 9905711, 7, True, 1))
        self.assertEqual((box.uid, box.number, box.cell, box.worn, box.count), (0xD79633, 7009230, 115, False, 233))
        self.assertEqual(card, Item(99, 9965201, 149, False, CARD, 233, 0))
        self.assertEqual(cards_in([worn, box, card]), [card])

    def test_which_ones_are_cards(self):
        half = Item(1, 5, 130, False, clean("\\gVeì VaÌo Map Cho Pheìp Auto (30 Phuìt)\\g".encode("cp1252")))
        self.assertEqual(half.name, "Vé Vào Map Cho Phép Auto (30 Phút)")
        first, worn = half._replace(uid=2, cell=101), half._replace(uid=3, cell=7, worn=True)
        self.assertEqual(cards_in([half, first, worn, half._replace(name="Vé Vào Map")]), [first, half])
        self.assertEqual((card_worn([half]), card_worn([worn])), (False, True))
        self.assertTrue(card_worn([worn._replace(worn=False)]))         # by its place alone

    def test_wp_in_boxes(self):
        boxes = [Item(1, 7034080, 115, False, "Hộp 3WP", 24440), Item(2, 7034090, 114, False, "Hộp 30WP", 22992),
                 Item(3, 7034100, 113, False, "Hộp 300WP", 4686)]           # read live on 2027-01-02
        others = [Item(4, 5, 116, False, "Thẻ Nâng Cấp Giáp WP", 9), Item(5, 6, 117, False, "Hộp Đạn", 50),
                  Item(6, 7034100, 3, True, "Hộp 300WP", 1)]
        self.assertEqual(wp_in(boxes + others), 2_168_880)
        self.assertEqual(wp_in(others), 0)

    def test_the_store_has_moved_in_the_ship(self):
        client = Client(store_at=0xC00)
        client.add(IN_BAG)
        self.assertEqual(len(Bag(client, SHIP).items()), 1)

    def test_nothing_there(self):
        with self.assertRaises(GameError):
            Bag(Client(), SHIP + 0x8000)
        with self.assertRaises(GameError):
            Bag(Client(), SHIP).items()

    def test_the_window(self):
        client = Client()
        reader = Bag(client, SHIP)
        self.assertEqual(reader.window(), Window(True, 317, 207, 7, 0))
        client.place(265, 63, 5, 1, shown=0)
        self.assertEqual(reader.window(), Window(False, 265, 63, 5, 1))
        client.put(BAR + 104, "<f", 0.0)
        with self.assertRaisesRegex(GameError, "laid out"):
            reader.window()

    def test_the_window_is_searched_for(self):
        reader, found = Bag(Client(linked=False), SHIP), None
        until = time.monotonic() + 5
        while not found and time.monotonic() < until:
            found = reader.window()
            time.sleep(0.01)
        self.assertEqual(found, Window(True, 317, 207, 7, 0))

    def test_where_a_cell_is(self):
        """The player clicked the card at 642, 667 on the star tab, scrolled down by one row."""
        x, y = Window(True, 317, 207, 5, 1).spot(149)
        self.assertTrue(abs(x - 642) <= 16 and abs(y - 667) <= 16, (x, y))
        self.assertIsNone(Window(True, 317, 207, 5, 1).spot(100))
        self.assertIsNone(Window(True, 317, 207, 5, 0).spot(150))
        self.assertEqual(Window(True, 0, 0, 7, 0).spot(100), (41, 302))


class UsingTest(unittest.TestCase):
    def go(self, change=lambda game: None, seconds=60, **city):
        rig = ready(**city)
        rig.game.push_to_city()
        change(rig.game)
        s = rig.run(seconds, until=lambda s: s.mode in ("flying", "idle") and rig.game.t > 1)
        return rig, s

    def used(self, change, left):
        rig, s = self.go(change)
        self.assertEqual((s.mode, rig.game.map), ("flying", TRAINING), (s.text, list(rig.worker.log)[-6:]))
        self.assertEqual((rig.game.cards, rig.game.other_used), (left, 0))
        return rig

    def refused(self, change, text, **city):
        rig, s = self.go(change, 300, **city)
        self.assertEqual((s.mode, s.good, rig.game.map), ("idle", False, CITY), s.text)
        self.assertIn(text, s.text)
        return rig

    def test_in_any_cell_on_both_tabs(self):
        for rows in (7, 5):
            for cell in (100, 109, 121, 137, 149, 154, 160, 199, 240):
                for step in (0, 9):
                    with self.subTest((rows, cell, step)):
                        def change(game):
                            game.fill([cell])
                            game.rows, game.step = rows, min(step, max(0, (max(game.items) - FIRST) // 10 + 1 - rows))
                        self.used(change, 0)

    def test_only_one_of_many(self):
        self.used(lambda game: game.fill([110, 120, 130, 154]), 3)

    def test_the_bag_is_somewhere_else(self):
        self.used(lambda game: setattr(game, "corner", (20, 60)), 4)

    def test_used_cards_that_stay_as_worn(self):
        self.used(lambda game: setattr(game, "wears", True), 4)

    def test_one_is_running_already(self):
        def change(game):
            game.wears, game.card_ends = True, game.t + 900
        self.used(change, 5)

    def test_the_bag_is_open_already(self):
        self.used(lambda game: setattr(game, "window", "bag"), 4)

    def test_the_first_double_click_is_lost(self):
        lost = []

        def change(game):
            real = game._use
            game._use = lambda cell: real(cell) if lost else lost.append(cell)
        self.used(change, 4)
        self.assertEqual(len(lost), 1)

    def test_it_hits_something_else(self):
        def change(game):
            real = game._use
            game._use = lambda cell: real(cell + 9)
        rig = self.refused(change, "hit another item (Pin)")
        self.assertEqual((rig.game.other_used, rig.game.cards), (1, 5))         # once, and never again

    def test_the_bag_sticks_out(self):
        rig = self.refused(lambda game: setattr(game, "corner", (310, 560)), "sticks out")
        self.assertEqual(rig.game.other_used, 0)

    def test_the_bag_cannot_be_read(self):
        rig = self.refused(lambda game: setattr(game, "reads", False), "cannot be read")
        self.assertEqual(rig.game.log, [])

    def test_the_card_never_works(self):
        rig = self.refused(lambda game: setattr(game, "_use", lambda cell: None), "")
        self.assertEqual((rig.game.cards, rig.game.other_used), (5, 0))

    def test_the_bag_never_opens(self):
        def change(game):
            real = game.tap
            game.tap = lambda key: None if key == CODES["I"] else real(key)
        rig = self.refused(change, "")
        self.assertEqual(rig.game.cards, 5)


if __name__ == "__main__":
    unittest.main()
