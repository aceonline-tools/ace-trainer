"""Reading the city's shops from memory laid out like the live client's."""
import struct
import unittest

from acetrainer import shop
from acetrainer.bag import MAIN, MAIN_SLOT
from acetrainer.game import GameError
from acetrainer.shop import Shops
from tests.test_bag import Client
from tests.test_game import BASE, HEAP

# read live on 2026-12-30
RECORD = "302300004e6861cc206469f263682063687579ead26e".ljust(88, "0") + "05001b045c675b5c"
SNOWBOUND = "372300005e1c00005c67536e6f77626f756e645c67205c795b4243555d5c7900".ljust(96, "0") + "a0860100"
AUTO = "33230000221c00005c7943686f20506865ec70204175746f5c7900".ljust(96, "0") + "a0860100"


KILLMARK = "23270000" + "4b696c6c6d61726b2053686f70".ljust(80, "0") + "1f001b04"
GOODS = ((9961734, 7000681, 25), (7043961, 7000681, 300), (shop.ACCESS, shop.POINTS, 2))        # item, paid with, how many


class City(Client):
    def __init__(self):
        super().__init__()
        self.slots = {}
        at = {}
        for i, name in enumerate((shop.SCENE, shop.PERSON, shop.FRAMES, shop.CITY, shop.OBJECT, shop.WARP, shop.BAR)):
            self.vt[name] = self._class(name, 0x7000 + 0x400 * i)
        for name, size in ((MAIN, 0x100), (shop.FRAMES, 0x200), (shop.CITY, 0x200), (shop.SCENE, 0x500),
                           (shop.PERSON, 0x900), (shop.WARP, 0x200), (shop.BAR, 0x100)):
            at[name] = self.object(name, size)
        self.at = at
        self.slots = {MAIN_SLOT: at[MAIN], shop.SCENE_SLOT: at[shop.SCENE], shop.PERSON_SLOT: at[shop.PERSON]}
        self.put(at[MAIN] + 32, "<Q", at[shop.FRAMES])
        self.put(at[shop.FRAMES] + 344, "<Q", at[shop.CITY])
        self.put(at[shop.WARP] + 184, "<Q", at[shop.BAR])
        self.put(at[shop.BAR] + 96, "<4i", 327, 619, 601, 795)
        self.put(at[shop.BAR] + 124, "<4i", 8, 21, 0, 0)
        self.put(at[shop.BAR] + 160, "<i", 1)
        self.parts = [self.part(9, 9008, (1190, 375, 5635)), self.part(9, 9307, (635, 338, 5081)), self.part(3, 1, (0, 0, 0))]
        self.vector(at[shop.SCENE] + 896, self.parts + [HEAP + 0x5000])
        self.vector(at[shop.WARP] + 432, [self.blob(SNOWBOUND), self.blob(AUTO)])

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
        address = self.object(shop.OBJECT, 512)
        self.put(address + 80, "<3f", *place)
        self.put(address + 449, "<B", kind)
        self.put(address + 452, "<H", building)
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
        if address - BASE in self.slots:
            return struct.pack("<Q", self.slots[address - BASE])[:size]
        return super().read(address, size)


class CardShop(City):
    """As it was with one card in the basket and the question open."""

    def __init__(self):
        super().__init__()
        for i, name in enumerate((shop.EVENT, shop.EVENT_BAR, shop.BUTTON, shop.BOXES, shop.BOX)):
            self.vt[name] = self._class(name, 0x9000 + 0x400 * i)
        s, bar, tick, boxes, self.box = (self.object(n, size) for n, size in (
            (shop.EVENT, 0x200), (shop.EVENT_BAR, 0x100), (shop.BUTTON, 0x100), (shop.BOXES, 0x200), (shop.BOX, 0x100)))
        self.shop, self.bar, self.boxes = s, bar, boxes
        self.slots[shop.BOXES_SLOT] = boxes
        self.vector(boxes + 232, [self.box])
        self.put(self.box + 64, "<5i", 119, 368, 313, 272, 102)
        self.put(tick + 104, "<4f", 835, 515, 38, 38)
        self.put(bar + 140, "<5i", 0, 601, 166, 910, 462)
        self.put(s + 112, "<Q", tick)
        self.put(s + 200, "<Q", bar)
        self.put(s + 224, "<6i", 3, -1, -1, -1, 2, -1)
        self.sells(10019)
        self.put(s + 392, "<IIQi", 9, 0, shop.ACCESS, 1)
        head, node, city = self.room(64), self.room(64), self.at[shop.CITY]
        self.put(head, "<3QH", node, node, node, 0x101)
        self.put(node, "<3QHxxxxxxQQ", head, head, head, 1, 31, s)
        self.put(city + 64, "<2Q", head, 1)
        self.put(city + 248, "<Q", self.blob(KILLMARK))

    def sells(self, number):
        start = self.room(104 * len(GOODS))
        for i, (item, paid, count) in enumerate(GOODS):
            self.put(start + 104 * i, "<IIQQQQ", number, 7 + i, item, 1, paid, count)
        self.put(self.shop + 272 + 24 * 3, "<3Q", start, start + 104 * len(GOODS), start + 104 * len(GOODS))


class ShopsTest(unittest.TestCase):
    def test_the_card_shop(self):
        city = CardShop()
        shops = Shops(city)
        self.assertEqual(shops.open(), (10019, False))
        goods = shops.goods(10019)
        self.assertEqual(goods.goods[2], (9, shop.ACCESS, 1, ((shop.POINTS, 2),)))
        self.assertEqual((len(goods.goods), goods.first, goods.chosen, goods.basket), (3, 0, 2, (9, 1)))
        self.assertEqual((goods.tick, goods.spot(2), goods.spot(2, True)), ((854, 534), (701, 257), (896, 247)))    # clicked live
        self.assertIsNone(goods._replace(first=3).spot(2))
        self.assertEqual(shops.question(), (474, 388))

    def test_the_card_shop_is_not_ready(self):
        city = CardShop()
        shops = Shops(city)
        self.assertIsNone(shops.goods(10000))           # another shop of that kind uses the same window
        city.sells(10000)
        self.assertIsNone(shops.goods(10019))           # its goods are still in it
        city.put(city.shop + 272 + 24 * 3, "<3Q", 0, 0, 0)
        self.assertIsNone(shops.goods(10019))
        self.assertIsNone(Shops(City()).goods(10019))

    def test_only_the_question_whether_to_buy_is_answered(self):
        city = CardShop()
        shops = Shops(city)
        city.put(city.box + 64, "<i", 120)
        self.assertIsNone(shops.question())
        city.put(city.box + 64, "<i", 119)
        city.vector(city.boxes + 232, [city.box, city.box])
        self.assertIsNone(shops.question())
        city.put(city.boxes + 232, "<3Q", 0, 0, 0)
        self.assertIsNone(shops.question())

    def test_another_layout_of_the_card_shop_is_refused(self):
        for at, kind, values in ((city_at, "<4i", v) for city_at, v in ((144, (0, 0, 0, 0)), (144, (601, 166, 910, 500)))):
            city = CardShop()
            city.put(city.bar + at, kind, *values)
            with self.assertRaisesRegex(GameError, "card shop is not laid out"):
                Shops(city).goods(10019)
        city = CardShop()
        city.put(city.box + 68, "<4i", 0, 0, 0, 0)
        with self.assertRaisesRegex(GameError, "question is not laid out"):
            Shops(city).question()

    def test_what_stands_there_and_is_pointed_at(self):
        city = City()
        shops = Shops(city)
        self.assertEqual(shops.standing(), [(9008, (1190, 375, 5635)), (9307, (635, 338, 5081))])
        self.assertIsNone(shops.pointed())
        for part, number in zip(city.parts, (9008, 9307, None)):
            city.put(city.at[shop.PERSON] + 2176, "<Q", part)
            self.assertEqual(shops.pointed(), number)

    def test_the_list(self):
        city = City()
        shops = Shops(city)
        self.assertEqual((shops.open(), shops.maps()), (None, None))
        city.open()
        self.assertEqual(shops.open(), (9008, True))
        maps = shops.maps()
        self.assertEqual(maps.maps, ((9015, "Snowbound [BCU]", 100000), (9011, "Cho Phép Auto", 100000)))
        self.assertEqual((maps.rows, maps.first, maps.chosen), (8, 0, 1))
        self.assertEqual((maps.spot(1), maps.spot(8)), ((464, 652), None))      # where it was clicked live
        self.assertEqual(maps._replace(first=1).spot(1), (464, 630))

    def test_another_layout_is_refused(self):
        city = City()
        city.open()
        city.put(city.at[shop.BAR] + 96, "<4i", 0, 0, 0, 0)
        with self.assertRaises(GameError):
            Shops(city).maps()
        city.put(city.at[shop.FRAMES] + 344, "<Q", city.at[shop.BAR])
        with self.assertRaisesRegex(GameError, "CINFCityBase"):
            Shops(city)


if __name__ == "__main__":
    unittest.main()
