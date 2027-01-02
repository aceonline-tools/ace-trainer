"""Reading the city's shops from memory laid out like the live client's."""
import struct
import unittest
from unittest import mock

from acetrainer import shop
from acetrainer.bag import MAIN, MAIN_SLOT
from acetrainer.game import GameError
from acetrainer.shop import Maps, Shops
from tests.test_bag import Client
from tests.test_game import BASE, HEAP

# read live on 2026-12-30
RECORD = "302300004e6861cc206469f263682063687579ead26e".ljust(88, "0") + "05001b045c675b5c"
SNOWBOUND = "372300005e1c00005c67536e6f77626f756e645c67205c795b4243555d5c7900".ljust(96, "0") + "a0860100"
AUTO = "33230000221c00005c7943686f20506865ec70204175746f5c7900".ljust(96, "0") + "a0860100"
# of the warp shop, read live on 2027-01-02, with only these two maps. The window lists them the other way round
LINES = (1, 0, 0, 9011, 0, 50, 50), (0, 0, 0, 9015, 1, 0, 0)
AREAS = ((1028, 1, 1058, 31, 3, -1), (-18, 79, 152, 125, 2, 0), (136, 418, 156, 450, 1, 0), (-22, 418, 322, 450, 0, 0),
         (340, 400, 684, 434, 0, 1))

KNOWN = tuple((*area[:5], LINES[area[5]][3] if area[5] >= 0 else 0) for area in AREAS)

OPEN = "0f270000" + "0" * 88            # the building record while the window behind `Cửa Hàng` is open: number 9999
SOLD = ((9961734, 7000681, 25), (7043961, 7000681, 300), (shop.ACCESS, shop.POINTS, 2))        # item, paid with, how many


class City(Client):
    def __init__(self):
        super().__init__()
        self.slots = {}
        at = {}
        for i, name in enumerate((shop.SCENE, shop.PERSON, shop.FRAMES, shop.CITY, shop.OBJECT, shop.WARP)):
            self.vt[name] = self._class(name, 0x7000 + 0x400 * i)
        for name, size in ((MAIN, 0x100), (shop.FRAMES, 0x200), (shop.CITY, 0x200), (shop.SCENE, 0x500),
                           (shop.PERSON, 0xA00), (shop.WARP, 0x200)):
            at[name] = self.object(name, size)
        self.at = at
        self.slots = {MAIN_SLOT: at[MAIN], shop.SCENE_SLOT: at[shop.SCENE], shop.PERSON_SLOT: at[shop.PERSON]}
        self.put(at[MAIN] + 32, "<Q", at[shop.FRAMES])
        self.put(at[shop.FRAMES] + 344, "<Q", at[shop.CITY])
        self.lines, self.areas = self.room(28 * 2), self.room(24 * len(AREAS))
        for i, line in enumerate(LINES):
            self.put(self.lines + 28 * i, "<7i", *line)
        for i, area in enumerate(AREAS):
            self.put(self.areas + 24 * i, "<6i", *area)
        self.lines_at = shop.LINES              # None: where the image has it
        self.vectors = [struct.pack("<3Q", at, at + size, at + size) for at, size in ((self.lines, 56), (self.areas, 24 * len(AREAS)))]
        self.parts = [self.part(9, 9008, (1190, 375, 5635)), self.part(9, 9307, (635, 338, 5081)), self.part(3, 1, (0, 0, 0))]
        self.vector(at[shop.SCENE] + 896, [HEAP + 0x5000, self.parts[1]])
        for a, b in zip(self.parts, self.parts[1:]):            # only the middle one is in the list; it leads to the others
            self.put(a + 8, "<Q", b)
            self.put(b + 16, "<Q", a)
        self.vector(at[shop.WARP] + 448, [self.blob(SNOWBOUND), self.blob(AUTO)])

    def object(self, name, size):
        address = self.room(size)
        self.put(address, "<Q", self.vt[name])
        return address

    def blob(self, text):
        raw = bytes.fromhex(text)
        address = self.room(64)
        self.heap[address - HEAP:address - HEAP + len(raw)] = raw
        return address

    def part(self, kind, building, place):
        address = self.object(shop.OBJECT, 624)
        self.put(address + 80, "<3f", *place)
        self.put(address + 513, "<B", kind)
        self.put(address + 516, "<H", building)
        return address

    def vector(self, at, values):
        start = self.room(8 * len(values))
        self.put(start, f"<{len(values)}Q", *values)
        self.put(at, "<3Q", start, start + 8 * len(values), start + 8 * len(values))

    def open(self):
        head, node, city = self.room(64), self.room(64), self.at[shop.CITY]
        self.put(head, "<3QH", node, node, node, 0x101)
        self.put(node, "<3QHxxxxxxQQ", head, head, head, 1, 5, self.at[shop.WARP])
        self.put(city + 64, "<2Q", head, 1)
        self.put(city + 248, "<Q", self.blob(RECORD))

    def read(self, address, size):
        if self.lines_at and address - BASE in (self.lines_at, self.lines_at + shop.AREAS):
            return self.vectors[address - BASE != self.lines_at][:size]
        if address - BASE in self.slots:
            return struct.pack("<Q", self.slots[address - BASE])[:size]
        return super().read(address, size)


class CashShop(City):
    """The window behind `Cửa Hàng` as it was with the card chosen: 2 goods for DP, then 3 for items."""

    def __init__(self):
        super().__init__()
        for i, name in enumerate((shop.CASH, shop.HUB, shop.BUTTON, shop.BOX)):
            self.vt[name] = self._class(name, 0x9000 + 0x400 * i)
        # the game's window manager of this fake is too short for the button, so it gets a longer one
        main = self.object(MAIN, 0xB00)
        self.put(main + 32, "<Q", self.at[shop.FRAMES])
        self.slots[MAIN_SLOT] = main
        cash, self.hub, self.button, self.box = (self.object(n, size) for n, size in (
            (shop.CASH, 0x100), (shop.HUB, 0x300), (shop.BUTTON, 0x100), (shop.BOX, 0x400)))
        self.put(main + 2600, "<Q", self.button)
        self.put(self.button + 104, "<4f", 908, 688, 55, 51)
        self.put(cash + 64, "<Q", self.hub)
        self.put(self.hub + 176, "<Q", self.box)
        self.put(self.box + 784, "<16s2Q", b"auto", 4, 15)
        self.put(self.hub + 340, "<5i", 4, -1, 0, 0, -1)
        self.put(self.hub + 368, "<i", 3)
        self.put(self.hub + 420, "<2i", 0, 1)
        self.offers = self.room(144 * 5)
        self.put(self.hub + 208, "<3Q", *[self.offers + n for n in (0, 720, 900)])
        for i in range(2):
            self.offer(i, 7043962 + i, 0, 50, 0, 0, 0)
        self.prices = self.room(104 * len(SOLD))
        for i, (item, paid, count) in enumerate(SOLD):
            self.put(self.prices + 104 * i, "<IIQQQQ", 10019, 7 + i, item, 1, paid, count)
            self.offer(2 + i, item, 3, count, 10019, 7 + i, i)
        self.price_list = struct.pack("<3Q", *[self.prices + n for n in (0, 104 * len(SOLD), 104 * len(SOLD))])
        self.shows([4])
        head, node, city = self.room(64), self.room(64), self.at[shop.CITY]
        self.put(head, "<3QH", node, node, node, 0x101)
        self.put(node, "<3QHxxxxxxQQ", head, head, head, 1, 0, cash)
        self.put(city + 64, "<2Q", head, 1)
        self.put(city + 248, "<Q", self.blob(OPEN))

    def offer(self, i, item, paid, cost, seller, own, entry):
        info = self.room(64)
        self.put(info, "<I", item)
        for at, layout, value in ((8, "<Q", info), (16, "<i", paid), (24, "<i", cost), (80, "<i", seller), (88, "<i", own), (96, "<i", entry)):
            self.put(self.offers + 144 * i + at, layout, value)

    def shows(self, indices):
        start = self.room(64)
        self.put(start, f"<{len(indices)}i", *indices)
        self.put(self.hub + 232, "<3Q", start, start + 4 * len(indices), start + 4 * len(indices))

    def read(self, address, size):
        if address - BASE == shop.PRICES:
            return self.price_list[:size]
        return super().read(address, size)


class ShopsTest(unittest.TestCase):
    def test_a_window_is_open(self):
        """Read live on 2026-12-31: the bag, the settings and the friends share one mark, two others have their own."""
        city = CashShop()
        for i, name in enumerate((shop.PILOT, shop.MISSIONS)):
            city.vt[name] = city._class(name, 0xA000 + 0x400 * i)
        main, pilot, missions = city.slots[MAIN_SLOT], city.object(shop.PILOT, 0x900), city.object(shop.MISSIONS, 0x100)
        with self.assertRaises(GameError):
            Shops(city).covered()
        city.put(main + 424, "<Q", pilot)
        city.put(main + 640, "<Q", missions)
        shops = Shops(city)
        self.assertFalse(shops.covered())               # the window behind `Cửa Hàng` is open, but that is told by open()
        for at in (main + 2384, pilot + 2208, missions + 176):
            city.put(at, "<i", 1)
            self.assertTrue(shops.covered())
            city.put(at, "<i", 7)
            with self.assertRaisesRegex(GameError, "not laid out as expected"):
                shops.covered()
            city.put(at, "<i", 0)
        self.assertFalse(shops.covered())

    def test_the_window_behind_the_button(self):
        city = CashShop()
        shops = Shops(city)
        self.assertEqual((shops.open(), shops.button()), ((9999, False), (935.5, 713.5)))
        card = (4, 1, ((shop.POINTS, 2),))
        self.assertEqual(shops.hub(), (card, (4,), "auto", 4, -1, -1, 3, False, 1))
        self.assertTrue(shops.hub().card.fair())
        city.shows([])
        city.put(city.hub + 420, "<2i", 1, 3)
        far = city.room(64)
        city.put(far, "<20s", b"something longer Auto")
        city.put(city.box + 784, "<Q8x2Q", far, 20, 31)
        self.assertEqual(shops.hub()[1:3] + shops.hub()[7:], ((), "something longer aut", True, 3))

    def test_it_is_not_open_or_not_ready(self):
        self.assertIsNone(Shops(City()).hub())
        city = CashShop()
        shops = Shops(city)
        city.put(city.hub + 208, "<3Q", 0, 0, 0)
        self.assertIsNone(shops.hub())
        city.put(city.at[shop.CITY] + 248, "<Q", 0)
        self.assertEqual((shops.open(), shops.hub()), (None, None))

    def test_the_card_is_told_by_its_numbers(self):
        for at, value in ((16, 0), (80, 10000), (88, 8), (96, 1)):
            with self.subTest(at):
                city = CashShop()
                city.put(city.offers + 144 * 4 + at, "<i", value)
                self.assertIsNone(Shops(city).hub().card)
        city = CashShop()
        city.put(struct.unpack_from("<Q", city.heap, city.offers + 144 * 4 + 8 - HEAP)[0], "<I", 7043961)
        self.assertIsNone(Shops(city).hub().card)

    def test_only_two_sp_points_are_fair(self):
        for count, price, fair in ((1, ((shop.POINTS, 2),), True), (1, ((shop.POINTS, 1),), True), (1, ((shop.POINTS, 3),), False),
                                   (1, ((shop.POINTS, 0),), False), (2, ((shop.POINTS, 2),), False), (1, (), False),
                                   (1, ((7000681, 2),), False), (1, ((shop.POINTS, 2), (7000681, 1)), False)):
            self.assertEqual(shop.Offer(4, count, price).fair(), fair)

    def test_the_price_shown_is_the_one_in_the_list(self):
        city = CashShop()
        city.put(city.offers + 144 * 4 + 24, "<i", 3)
        with self.assertRaisesRegex(GameError, "another price"):
            Shops(city).hub()

    def test_the_list_of_prices_after_an_update(self):
        city = CashShop()
        found, city.price_list = city.price_list, bytes(24)
        shops = Shops(city)
        self.assertIsNone(shops.hub().card)
        city.image[0x4E08:0x4E08 + 24] = found
        self.assertIsNone(shops.hub().card)             # it is looked for only once
        self.assertEqual(Shops(city).hub().card.index, 4)

    def test_another_layout_of_the_window_is_refused(self):
        for where, at, layout, values in (("hub", 420, "<i", (7,)), ("hub", 340, "<i", (5000,)), ("hub", 368, "<i", (-3,)),
                                          ("box", 800, "<2Q", (900, 15))):
            with self.subTest(at):
                city = CashShop()
                city.put(getattr(city, where) + at, layout, *values)
                with self.assertRaisesRegex(GameError, "not laid out"):
                    Shops(city).hub()
        city = CashShop()
        city.put(city.button + 104, "<4f", 0, 0, 0, 0)
        with self.assertRaisesRegex(GameError, "shop button"):
            Shops(city).button()

    def test_what_stands_there_and_is_pointed_at(self):
        city = City()
        shops = Shops(city)
        self.assertEqual(sorted(shops.standing()), [(9008, (1190, 375, 5635)), (9307, (635, 338, 5081))])
        self.assertIsNone(shops.pointed())
        for part, number in zip(city.parts, (9008, 9307, None)):
            city.put(city.at[shop.PERSON] + shop.UNDER, "<Q", part)
            self.assertEqual(shops.pointed(), number)

    def test_the_list(self):
        city = City()
        shops = Shops(city)
        self.assertEqual((shops.open(), shops.maps()), (None, None))
        city.open()
        self.assertEqual(shops.open(), (9008, True))
        maps = shops.maps()
        self.assertEqual(maps.maps, ((9015, "Snowbound [BCU]", 100000), (9011, "Cho Phép Auto", 100000)))
        self.assertEqual(maps.areas, KNOWN)
        self.assertEqual((maps.spot(9011, (1024, 687)), maps.spot(9015, (1024, 687))), ((282, 434), (644, 417)))   # clicked live
        self.assertEqual((maps.spot(5, (1024, 687)), maps.spot(9011, (1024, 430))), (None, None))

    def test_the_list_after_an_update(self):
        """What can be clicked is at another place of the exe then, and may be empty at first."""
        city = City()
        city.open()
        shops, city.lines_at = Shops(city), None
        city.image[0x4D00:0x4D18] = city.vectors[1]             # fits, but there are no maps beside it
        self.assertIsNone(shops.maps())
        city.image[0x4E08:0x4E20], city.image[0x4E08 + shop.AREAS:0x4E20 + shop.AREAS] = city.vectors
        with mock.patch("acetrainer.shop.time.monotonic", return_value=1e9):
            self.assertEqual(shops.maps().areas, KNOWN)
        self.assertEqual(shops.maps().areas, KNOWN)

    def test_never_beside_the_row_of_the_map(self):
        """Not on the star or what closes the window, and not where the window ends."""
        maps = Maps(((7, "", 1),), ((0, 10, 200, 40, 0, 7), (150, 10, 170, 40, 1, 7)))
        self.assertIsNone(maps.spot(7, (1024, 687)))
        self.assertEqual(maps._replace(areas=maps.areas[:1]).spot(7, (1024, 687)), (160, 25))
        self.assertEqual(maps._replace(areas=((702, 10, 1046, 40, 0, 7),)).spot(7, (1024, 687)), (984, 25))
        self.assertIsNone(maps._replace(areas=((1000, 10, 1046, 40, 0, 7),)).spot(7, (1024, 687)))

    def test_another_layout_is_refused(self):
        city = City()
        city.open()
        for at, value in ((16, 4), (16, -1), (20, 2), (8, 1000)):           # kind, kind, map, right end
            city.put(city.areas + at, "<i", value)
            self.assertIsNone(Shops(city).maps(), (at, value))
            city.put(city.areas, "<6i", *AREAS[0])
        for line, at, value in ((0, 0, 0), (0, 12, 9015), (1, 0, 5)):       # the same map twice, another number, no such map
            city.put(city.lines + 28 * line + at, "<i", value)
            self.assertIsNone(Shops(city).maps(), (line, at, value))
            city.put(city.lines + 28 * line, "<7i", *LINES[line])
        self.assertTrue(Shops(city).maps())
        city.put(city.at[shop.FRAMES] + 344, "<Q", city.at[shop.WARP])
        with self.assertRaisesRegex(GameError, "CINFCityBase"):
            Shops(city)


if __name__ == "__main__":
    unittest.main()
