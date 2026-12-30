"""python -m unittest spike/test_bag.py   (from the AceTrainer folder)"""
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import bag
from acetrainer import game
from tests.test_game import BASE, HEAP, SHIP, FakeMemory

STORE, HEAD, ITEMS, NODES, INFO = 0x9000, 0x9800, 0xA000, 0xB000, 0xC000


class World(FakeMemory):
    def __init__(self, cells, linked=True):
        super().__init__(game.SHIP_SLOT)
        self.t, self.events, self.said = 0.0, [], []
        store, item, bar = (self._class(n, 0x5000 + 0x400 * i)
                            for i, n in enumerate((b"CStoreData", b"CItemInfo", b"CINFArenaScrollBar")))
        self.q(0xE000, bar)
        struct.pack_into("<i", self.heap, 0xE000 + 40, 3)
        self.q(0xF000 + 16, HEAP + 0xE000)
        struct.pack_into("<2i", self.heap, 0xF000 + 0x60, 546, 167)
        q = self.q
        if linked:
            q(SHIP + 0x1F0, HEAP + STORE)
        q(STORE, store)
        q(STORE + 0x40, HEAP + HEAD)
        q(STORE + 0x48, len(cells))
        self.heap[HEAD + 25] = 1
        nodes = [HEAP + NODES + 0x40 * i for i in range(len(cells))]
        q(HEAD + 8, nodes[0])
        for i, cell in enumerate(cells):                # a chain to the right is a tree too
            at, it = NODES + 0x40 * i, ITEMS + 0x100 * i
            q(at, HEAP + HEAD)
            q(at + 16, nodes[i + 1] if i + 1 < len(cells) else HEAP + HEAD)
            q(at + 40, HEAP + it)
            q(it, item)
            q(it + bag.UID, 7000 + i)
            struct.pack_into("<i", self.heap, it + bag.NUM, 500 + i)
            q(it + bag.INFO, HEAP + INFO + 0x100 * i)
            struct.pack_into("<2I", self.heap, it + bag.OWNER, 0xABCDEF, 0xABCDEF)
            struct.pack_into("<2i", self.heap, it + bag.COUNT, 3 + i, cell)
            text = b"Access card %d" % i
            self.heap[INFO + 0x100 * i + 12:INFO + 0x100 * i + 12 + len(text)] = text

    _class = None

    def q(self, at, value):
        struct.pack_into("<Q", self.heap, at, value)

    def sleep(self, seconds):
        self.t += seconds
        while self.events and self.events[0][0] <= self.t:
            self.events.pop(0)[1]()


def _class(self, name, at):
    text = b".?AV" + name + b"@@\0"
    self.image[at:at + len(text)] = text
    struct.pack_into("<6I", self.image, at + 0x100, 1, 0, 0, at - 16, 0, at + 0x100)
    struct.pack_into("<Q", self.image, at + 0x200, BASE + at + 0x100)
    return BASE + at + 0x208


World._class = _class


class Mouse:
    def __init__(self):
        self.found = []

    def take(self):
        return self.found.pop(0) if self.found else None


class BagTest(unittest.TestCase):
    def test_drag_is_written_down(self):
        for linked in (True, False):
            with self.subTest(linked):
                w, mouse = World([100, 113, 5], linked), Mouse()
                b = bag.Bag(w, HEAP + SHIP)
                self.assertTrue(b.find())
                self.assertIn("ship+496 -> store, maps at ['+64']" if linked else "by searching, 3 items", b.how)
                w.events = [(1.0, lambda: mouse.found.append("up at 5, 6 of 1008 x 729")),
                            (1.1, lambda: struct.pack_into("<i", w.heap, ITEMS + bag.CELL, 101)),
                            (1.2, lambda: struct.pack_into("<i", w.heap, 0xE000 + 40, 4)),
                            (1.1, lambda: struct.pack_into("<i", w.heap, 0xF000 + 8, 77))]
                out = bag.watch(b, mouse, lambda: w.t > 3, [HEAP + 0xF000], lambda: w.t, w.sleep, w.said.append)
                text = "\n".join(out)
                self.assertIn("item 500  x3  cell 100 (row 1, column 1)  'Access card 0'", text)
                self.assertIn("item 501  x4  cell 113 (row 2, column 4)", text)
                self.assertIn("cell 5 (not in a cell)", text)
                self.assertIn("cell 101 (row 1, column 2)  'Access card 0'   [+56: 100 -> 101]", text)
                self.assertIn("last item: item 501", text)
                self.assertIn("bag window 0: +96: 546, +100: 167", text)
                self.assertIn("scroll bar 0: +4: 1, +40: 3", text)
                self.assertIn("scroll bar 0 +40: 3 -> 4", text)
                self.assertIn("mouse up at 5, 6", text)
                self.assertIn("bag window +8: 0 -> 77", text)
                self.assertNotIn(struct.pack("<I", 0xABCDEF).hex(), text)       # no account number in the report

    def test_nothing_there(self):
        b = bag.Bag(FakeMemory(game.SHIP_SLOT), HEAP + SHIP)
        self.assertFalse(b.find())
        self.assertIn("class name", b.how)

    def test_a_broken_map(self):
        w = World([100, 101])
        w.q(NODES + 16, HEAP + NODES)                   # points to itself
        self.assertEqual(len(bag.Bag(w, HEAP + SHIP)._walk(HEAP + STORE + 0x40)), 1)
        w.q(HEAD + 8, 0x1234567812345678)
        self.assertEqual(bag.Bag(w, HEAP + SHIP)._walk(HEAP + STORE + 0x40), [])


if __name__ == "__main__":
    unittest.main()
