"""Runs the probe against a fake process image. Proves the parsing, not the real client's layout."""
import struct
import unittest

import probe

BASE, HEAP = 0x140000000, 0x20000000
ID_AT = 3256


class FakeMem:
    def __init__(self, with_rtti=True):
        img, self.vt = bytearray(0x8000), {}
        for i, c in enumerate(("CShuttleChild", "CMonsterData")):
            td, col, vt = 0x1000 + i * 0x100, 0x2000 + i * 0x100, 0x3000 + i * 0x100
            if with_rtti:
                name = b".?AV" + c.encode() + b"@@\0"
                img[td + 16:td + 16 + len(name)] = name
            struct.pack_into("<6I", img, col, 1, 0, 0, td, 0, col)
            struct.pack_into("<Q", img, vt, BASE + col)
            self.vt[c] = BASE + vt + 8
        self.img, self.heap = bytes(img), bytearray(0x40000)
        ship = 0x100
        self.obj(ship, "CShuttleChild", (100, 200, 300))
        n = ship + ID_AT
        struct.pack_into("<I", self.heap, n, 70123)
        for k, v in dict(hp_max=900, hp=450.0, fuel_max=300, fuel=120.0).items():
            off, t = probe.CHARACTER[k]
            struct.pack_into("<" + t, self.heap, n + off, v)
        for i, (x, hp) in enumerate(((160, 40), (1100, 75), (110, 90))):
            o = 0x8000 + i * 0x8000
            self.obj(o, "CMonsterData", (x, 200, 300))
            struct.pack_into("<HxxiihxxQ", self.heap, o + 0x700, 5 + i, hp, 2010100, 1, 0)
            struct.pack_into("<i", self.heap, o + 0x700 + 40, 100)

    def obj(self, at, cls, pos):
        struct.pack_into("<Q", self.heap, at, self.vt[cls])
        struct.pack_into("<12f", self.heap, at + 48, *pos, *pos, 0, 1, 0, 0, 0, 1)

    def module(self):
        return BASE, len(self.img)

    def heap_regions(self):
        yield HEAP, len(self.heap)

    def read(self, addr, size):
        start, blob = (BASE, self.img) if addr >= BASE else (HEAP, self.heap)
        return bytes(blob[addr - start:addr - start + size]).ljust(size, b"\0")


class ProbeTest(unittest.TestCase):
    def test_reads_player_and_monsters(self):
        s = probe.Probe(FakeMem(), 70123).snapshot()
        self.assertEqual(s["pose_offset"], 48)
        self.assertEqual(s["player"]["position"], (100, 200, 300))
        st = s["player"]["stats"]
        self.assertEqual((st["hp"], st["hp_max"], st["fuel"]), (450, 900, 120))
        self.assertEqual([(m["distance"], m["hp"], m["hp_max"]) for m in s["monsters"]],
                         [(10, 90, 100), (60, 40, 100), (1000, 75, 100)])

    def test_dead_monster_disappears(self):
        mem = FakeMem()
        p = probe.Probe(mem, 70123)
        struct.pack_into("<Q", mem.heap, 0x8000, 0)
        self.assertEqual(len(p.snapshot()["monsters"]), 2)

    def test_wrong_id_gives_no_stats(self):
        s = probe.Probe(FakeMem(), 999).snapshot()
        self.assertIsNone(s["player"]["stats"])
        self.assertIsNotNone(s["player"]["position"])

    def test_real_bytes_from_the_live_client(self):
        """HP and position as printed by the real game on 2026-12-29."""
        ship = bytes.fromhex("87faf54428393e44e117164587faf54428393e44e1171645799ff7befbde563fbe277e3e3a60a6bc59a38b3e833d76bf")
        blob = bytearray(4096)
        blob[48:96] = ship
        struct.pack_into("<I", blob, 3256, 6165)
        struct.pack_into("<if", blob, 3400, 7245, 7245.0)
        self.assertEqual(probe.pose_offsets(blob), [48])
        at, f = probe.read_character(blob, 6165)
        self.assertEqual((at, f["hp"], f["hp_max"]), (3256, 7245, 7245))

    def test_no_class_names_stops(self):
        with self.assertRaises(probe.ProbeError):
            probe.Probe(FakeMem(with_rtti=False), 70123)


if __name__ == "__main__":
    unittest.main()
