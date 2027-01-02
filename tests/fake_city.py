"""A stand-in for the city: stairs, walls, a camera that swings behind the character, windows, an NPC and cards.

Streets, speeds and the places of buttons are those of the trip recorded live on 2026-12-29. The clicking is worked
out from the screen by following the line of sight, not with the app's own shortcuts.
"""
import math

from acetrainer.game import GameError
from acetrainer.bag import ACROSS, ALL, FIRST, Item, Window
from acetrainer.shop import ACCESS, CART, CONFIRM, FEWER, HUB_NUMBER, MORE, POINTS, Hub, Maps, Offer
from acetrainer.state import State
from acetrainer.store import DIGITS, FEE, KEEP, MOST, NEXT_TAB, SPI_FIELD, TAB, Store
from acetrainer.streets import SHIFT
from acetrainer.trip import CODES
from acetrainer.view import View
from acetrainer.pad import on_popup
from tests.fake import FRAME, FakeGame

TRAINING, CITY = 9011, 1051
LOW, HIGH = 303.4, 373.7
FLOORS = [(780, 960, 5190, 5262), (905, 945, 5262, 5412), (890, 1260, 5412, 5560), (1190, 1235, 5560, 5665)]
# The window behind `Cửa Hàng`, as read live on 2026-12-31. Its own places, in pixels from the middle of the game window
CARD_AT, SOLD = 318, 544                # index of the access card, and how many goods there are
CARD_OFFER = Offer(CARD_AT, 1, ((POINTS, 2),))
GROUPS = {0: range(103), 10: range(103, 221), 15: range(221, 314), 16: range(314, SOLD)}        # line on the left: what it shows
HUB_BUTTONS = {CART: (374, 285), FEWER: (-66, 47), MORE: (34, 47), CONFIRM: (-38, 142), 14: (38, 142), 1: (392, -297)}
KEYS = {0x1E: "a", 0x16: "u", 0x14: "t", 0x18: "o"}
NPC = (1217.0, 5655.0)
END = (1214.3, HIGH, 5627.0)
TICK, SLOT, ENTRY = (0.4792, 0.5802), (0.38, 0.786), (0.4534, 0.476)     # places of the buttons
WINDOW = (1008, 729)
SHOP, OTHER = 9008, 9282                 # numbers of the NPC's building, and of a shop beside the way
STORE, CLERKS, STORE_AT, BAG_AT = 9007, [(1447, 4874), (1469, 4912)], (570, 127), (144, 99)     # the warehouse; its window
#                                         and the bag beside it, as read live on 2027-01-01
LEFT, MIDDLE, RIGHT = (-22, 322), (340, 684), (702, 1046)       # columns of the warp shop, for a window of 1024 x 687
MAPS = [(9015, "Snowbound [BCU]", 100000), (TRAINING, "Cho Phép Auto", 100000)] + [(3000 + i, f"Map {i}", 100 * i) for i in range(26)]
CARD = "Vé Vào Map Cho Phép Auto (3 Tiếng)"
CORNER = 310, 207                       # of the bag window; its first cell is 25, 286 further
TAN = math.tan(math.radians(34))
PITCH, REACH = math.degrees(math.atan2(64, 95)), math.hypot(95, 64)      # the recorded camera: degrees down, distance


def floor(x, z, floors=FLOORS):
    for x0, x1, z0, z1, *heights in floors:
        if x0 <= x <= x1 and z0 <= z <= z1:
            if heights:
                return heights[0] + (heights[1] - heights[0]) * (z - z0) / (z1 - z0)
            return LOW + (HIGH - LOW) * max(0.0, min(1.0, (z - 5262) / 150))
    return None


def near(a, b, reach=0.03):
    return math.dist(a, b) < reach


class FakeCity(FakeGame):
    def __init__(self, cards=5, arrivals=((851.0, 5269.0 - 20, -173),), **more):
        super().__init__(pos=(1355, 1043, 8414), map_id=TRAINING, **more)
        self.arrivals, self.visits = list(arrivals), 0
        self.card_ends, self.window, self.last_click = 1800.0, None, (-9, (0, 0))
        self.floors, self.window_size, self.seen = FLOORS, WINDOW, []
        self.heading = self.yaw = 0.0
        self.goal, self.log, self.city = None, [], CITY
        self.npc, self.high = NPC, HIGH
        self.near = self.zoom = 1.0             # the camera's distance on arrival, as a share of the recorded one
        self.wheel_way, self.drag_gain, self.drags = 1, 0.3, []         # degrees for a pixel
        self.crowds = ()                        # where players stand on the screen: a drag that begins there does nothing
        self.pitch, self.tilt_gain, self.blocks = PITCH, 0.57, []        # blocks: (x, z, radius, height) in the way of clicks and feet
        self.fragile = 0                        # degrees around straight back that take the direction away for good
        self.answer, self.opens = 0.0, None     # seconds until the NPC's window opens, and when it will
        self.unheard = 0                        # double clicks on the map entry that the game will miss
        self.maps_there, self.armed = list(MAPS), None         # the warp shop; the map it asks a second click for
        self.shops_work = True                  # whether the shops can be read
        self.asleep = 0                         # clicks on the NPC's list that the game will miss
        self.stalls = []                        # (x, z) of parts of another shop
        self.went = None                        # number of a wrong map it went to
        self.lost, self.menus = False, 0         # menus: how often Esc was pressed without a window
        self.other_used = 0                     # double clicks on anything but a card
        self.items = {}                         # cell: Item
        self.wears = False                      # a used card stays, as worn, until the time runs out
        self.step, self.rows, self.corner, self.reads = 0, ALL, CORNER, True
        self.fill([121 + i for i in range(cards)])
        self.card, self.picked, self.many, self.group, self.text = CARD_OFFER, -1, 1, 0, ""      # the window behind `Cửa Hàng`
        self.typing = self.asking = False
        self.sent, self.arrives, self.deaf = 0, None, 0         # deaf: clicks in the shop that do nothing
        self.clerks, self.spi = [], 100_000_000
        self.stores, self.tab, self.amount = [0] * 4, 0, None   # SPI in each warehouse; the open one; what is typed, if asked
        self.question, self.sticks = None, False        # kind of another question in the way; whether Esc leaves it
        self.leaves_bag = False                 # the bag stays open when the warehouse closes
        self.broken = 0                         # deposits that the game does not carry out
        self.locked_tabs = ()
        self.stays = False                      # Esc does not close windows
        self.shut = 0                           # clicks on its button that do nothing
        self.aside = 0                          # pixels by which it stands elsewhere than expected
        self.delay = 0.5                        # seconds until what was bought is in the bag. None: never

    def with_points(self, count):
        self.items[112] = Item(112, POINTS, 112, False, "SP Point", count)
        return self

    @property
    def points(self):
        return self.items[112].count

    # the bag
    def fill(self, cells, last=154):
        """Cards in these cells, other things in the rest up to the last."""
        self.items = {c: Item(1000 + c, 9965201, c, False, CARD) if c in cells else Item(c, 7, c, False, "Pin", 5)
                      for c in range(FIRST, max([last, *cells]) + 1)}

    @property
    def cards(self):
        return sum(i.name == CARD for i in self.items.values())

    def read_items(self):
        if not self.reads:
            raise GameError("The bag cannot be read.")
        worn = [Item(1, 9965201, 7, True, CARD)] if self.wears and self.card_ends > self.t else []
        return [*self.items.values(), *worn]

    def read_window(self):
        return Window(self.window == "bag", *self.corner, self.rows, self.step)

    def _cell(self, x, y):
        """The cell under a place on the screen, else None."""
        column = (x * self.window_size[0] - self.corner[0] - 25) // 32
        row = (y * self.window_size[1] - self.corner[1] - 286) // 32 - (ALL - self.rows)
        return FIRST + int(row + self.step) * ACROSS + int(column) if 0 <= column < ACROSS and 0 <= row < self.rows else None

    # the shops
    def standing(self):
        if not self.shops_work:
            raise GameError("The shops cannot be read.")
        return [(SHOP, (self.npc[0], self.high, self.npc[1])), *((STORE, (x, self.high, z)) for x, z in self.clerks), *((OTHER, (x, floor(x, z, self.floors), z)) for x, z in self.stalls)]

    def pointed(self):
        found = self._under(*((v + 1) / 2 for v in self.at))
        return found if isinstance(found, int) else None

    def open(self):
        if not self.shops_work:
            raise GameError("The shops cannot be read.")
        return {"npc": (SHOP, True), "store": (STORE, False), "stall": (OTHER, False), "hub": (HUB_NUMBER, False)}.get(self.window) if self.inside() else None

    def covered(self):
        if not self.shops_work:
            raise GameError("The shops cannot be read.")
        return self.inside() and self.window in ("bag", "menu", "character", "missions")

    def maps(self):
        return Maps(tuple(self.maps_there), self._areas()) if self.window == "npc" else None

    def _areas(self):
        """What can be clicked in the warp shop: it stands in the middle, and is cut off where the window is smaller."""
        out = [(1028, 1, 1058, 31, 3, -1), (-18, 79, 152, 125, 2, len(self.maps_there) - 1)]
        for i in range(len(self.maps_there)):
            (left, right), row = (LEFT, MIDDLE, RIGHT)[i // 16], i % 16
            out += [(136, 162 + 32 * row, 156, 194 + 32 * row, 1, i)] if i == 1 else []
            out.append((left, 162 + 32 * row, right, 194 + 32 * row, 0, i))
        x, y = (self.window_size[0] - 1024) // 2, (self.window_size[1] - 687) // 2
        return tuple((a + x, b + y, c + x, d + y, kind, self.maps_there[i][0] if i >= 0 else 0) for a, b, c, d, kind, i in out)

    def button(self):
        return self.window_size[0] - 73, self.window_size[1] - 16

    def _shown(self):
        there = GROUPS[self.group]
        if not self.text:
            return tuple(there)
        found = self.card and self.group in (0, 16) and self.text in "ve vao map cho phep auto (3 tieng)"
        return (*(there if len(self.text) < 3 else ())[:5], *([self.card.index] if found else ()))

    def _in_hub(self, x, y):
        """(tile, line on the left, button) at a place in pixels from the middle of the game window."""
        x -= self.aside
        for number, (a, b) in HUB_BUTTONS.items():
            if math.dist((x, y), (a, b)) < 13 and (number in (CART, 1)) != self.asking:
                return -1, -1, number
        if self.asking:
            return -1, -1, 0
        if -410 < x < -178 and -223 < y < 175:
            return -1, {0: 0, 9: 10, 10: 15, 11: 16}.get(int((y + 223) // 32), 1), 0
        column, row = (x + 57 + 83) / 181.5, (y + 181.5 + 69) / 152
        if 0 <= column < 3 and 0 <= row < 3 and column % 1 < 0.91 and row % 1 < 0.9:
            tile = int(row) * 3 + int(column)
            return tile if tile < len(self._shown()) else -1, -1, 0
        return -1, -1, 0

    def hub(self):
        if self.window != "hub":
            return None
        tile, line, under = self._in_hub(*(v * size / 2 for v, size in zip(self.at, self.window_size)))
        return Hub(self.card, self._shown(), self.text, self.picked, tile, line, under, self.asking, self.many)

    def _click_hub(self, x, y):
        x, y = (x - 0.5) * self.window_size[0], (y - 0.5) * self.window_size[1]
        if self.deaf:
            self.deaf -= 1
            return
        tile, line, under = self._in_hub(x, y)
        self.typing = not self.asking and -403 < x < -143 and -314 < y < -279
        if tile >= 0:
            self.picked = self._shown()[tile]
        elif line in GROUPS:
            self.group = line
        elif under == CART:
            self.asking, self.many = self.picked >= 0, 1
        elif under in (FEWER, MORE):
            self.many = max(1, self.many + (1 if under == MORE else -1))
        elif under == 14:
            self.asking = False
        elif under == 1:
            self.window = None
        elif under == CONFIRM:
            assert self.card and self.picked == self.card.index, "bought something else"
            self.asking, self.sent, self.arrives = False, self.sent + 1, self.delay and self.t + self.delay

    def _receive(self):
        """What was bought, however many that are."""
        self.arrives = None
        for number, each in self.card.price:
            cell, item = next((c, i) for c, i in self.items.items() if i.number == number)
            self.items[cell] = item._replace(count=item.count - each * self.many)
        for _ in range(self.many):
            cell = max(self.items) + 1
            self.items[cell] = Item(5000 + cell, ACCESS, cell, False, CARD)

    def _line(self, x, y):
        """(kind, entry) of the warp shop under a place on the screen, else None."""
        x, y = x * self.window_size[0], y * self.window_size[1]
        found = next((area[4:] for area in self._areas() if area[0] <= x < area[2] and area[1] <= y < area[3]), None)
        return found and (found[0], next((i for i, m in enumerate(self.maps_there) if m[0] == found[1]), None))

    def wheel(self, notches):
        if self.window == "bag" and self._cell(*((v + 1) / 2 for v in self.at)):
            rows = (max(self.items) - FIRST) // ACROSS + 1
            self.step = min(max(0, rows - self.rows), max(0, self.step - notches))
        elif self.inside() and not self.window:
            self.zoom = min(max(1.0, self.near), max(0.1, self.zoom + 0.06 * notches * self.wheel_way))

    def drag(self, pixels, down=0, start=(0.0, 0.0)):
        self.drags += [v for v in (pixels, down) if v]
        if self.inside() and not self.window and start not in self.crowds:
            self.yaw += math.radians(pixels * self.drag_gain)
            self.pitch = max(PITCH - 86, min(PITCH + 51.6, self.pitch + down * self.tilt_gain))      # the source: -1.5 to 0.9

    def _use(self, cell):
        item = self.items.get(cell)
        if item and item.name == CARD:
            if not self.card_ends > self.t:
                del self.items[cell]
                self.card_ends = self.t + 1800
        elif item:
            self.other_used += 1
            self.items[cell] = item._replace(count=item.count - 1)

    def inside(self):
        return self.map == self.city

    def push_to_city(self):
        x, z, heading = self.arrivals[self.visits % len(self.arrivals)]
        self.visits += 1
        self.map, self.pos, self.goal, self.window = self.city, (x, floor(x, z, self.floors), z), None, "supply"
        self.heading = self.yaw = math.radians(heading)
        self.card_ends, self.lost, self.zoom, self.pitch = 0.0, False, self.near, PITCH
        self.down.clear()

    def state(self):
        if not self.inside():
            return super().state()
        nose = (0.0, 0.0, 0.0) if self.lost else (math.sin(self.heading), 0.0, math.cos(self.heading))
        return State(self.pos, nose, (0.0, 1.0, 0.0), 900.0, 900,
                     self.map, 0)

    def _frame(self):
        if not self.inside():
            super()._frame()
            if self.t > self.card_ends:
                self.push_to_city()
            return
        if self.arrives and self.t >= self.arrives:
            self._receive()
        if self.opens and self.t >= self.opens:
            self.window, self.goal, self.opens, self.armed = "npc", None, None, None
        if not self.goal:
            return
        dx, dz = self.goal[0] - self.pos[0], self.goal[1] - self.pos[2]
        left, step = math.hypot(dx, dz), 125 * FRAME
        x, z = (self.goal if left <= step else (self.pos[0] + dx / left * step, self.pos[2] + dz / left * step))
        height = floor(x, z, self.floors)
        if height is None or any(math.hypot(x - a, z - b) < r for a, b, r, _ in self.blocks):     # a wall
            self.goal = None
            return
        self.pos = (x, height, z)
        self.yaw += ((self.heading - self.yaw + math.pi) % (2 * math.pi) - math.pi) * 5 * FRAME
        if left <= step:
            self.goal = None

    # the camera
    def _camera(self):
        """(eye, right, up, forward)"""
        x, y, z = self.pos
        tilt = math.radians(self.pitch)
        back, high = REACH * self.zoom * math.cos(tilt), REACH * self.zoom * math.sin(tilt)
        eye = (x - back * math.sin(self.yaw), y + 9 + high, z - back * math.cos(self.yaw))
        f = [a - b for a, b in zip((x, y + 9, z), eye)]
        n = math.sqrt(sum(v * v for v in f))
        f = [v / n for v in f]
        r = (math.cos(self.yaw), 0.0, -math.sin(self.yaw))
        u = (f[1] * r[2] - f[2] * r[1], f[2] * r[0] - f[0] * r[2], f[0] * r[1] - f[1] * r[0])
        return eye, r, u, f

    def read_camera(self):
        eye, *axes = self._camera()
        m = []
        for i in range(3):
            m += [a[i] for a in axes] + [0.0]
        m += [-sum(e * v for e, v in zip(eye, a)) for a in axes] + [1.0]
        return View(m, 1 / TAN * self.window_size[1] / self.window_size[0], 1 / TAN)

    # clicks and keys
    def size(self):
        return self.window_size if self.front else None

    def click(self, x, y, hold=0.04):
        self.at = self.placed = (2 * x - 1, 2 * y - 1)
        double = self.t - self.last_click[0] < 0.45 and near((x, y), self.last_click[1], 0.005)
        self.last_click = (self.t, (x, y))
        if not self.inside():
            return
        self.log.append((round(self.t, 2), self.window, round(x, 3), round(y, 3)))
        if self.window == "supply":
            if near((x, y), TICK):
                self.window = None
        elif self.window == "bag":
            if double:
                self._use(self._cell(x, y))
        elif self.window in ("character", "missions"):
            raise AssertionError(f"clicked into the {self.window} window, where some buttons cost something")
        elif self.window == "hub":
            self._click_hub(x, y)
        elif self.window == "store":
            self._click_store(x, y)
        elif self.window == "npc":
            kind, line = self._line(x, y) or (None, None)
            assert kind in (None, 0), f"clicked what is not a map: {kind}"
            if line is None or self.asleep:
                self.asleep = max(0, self.asleep - 1)
                return
            number, _, fee = self.maps_there[line]
            asked = self.armed and self.armed[0] == number and self.t - self.armed[1] < 4
            if asked and self.t - self.armed[1] < 0.5:          # a double click counts as one
                return
            if not asked and fee >= 1000:
                self.armed = number, self.t
            elif self.unheard:
                self.unheard -= 1
            elif number != TRAINING:
                self.went = number
            elif self.card_ends > self.t:
                self.map, self.window = TRAINING, None
                self.pos, self.dir, self.up = (800.0, 1000.0, 9440.0), (0.0, 0.0, -1.0), (0.0, 1.0, 0.0)
                self.speed, self.rate = 288.0, [0.0, 0.0]
        elif self.window in (None, "chat") and near((x, y), [a / b for a, b in zip(self.button(), self.window_size)], 0.02):
            if self.shut:
                self.shut -= 1
            else:
                self.window, self.goal, self.asking, self.typing = "hub", None, False, False
        elif self.window in (None, "chat"):
            if on_popup((x, y), self.window_size):
                raise AssertionError(f"clicked at {x:.2f} {y:.2f}, where the game has a button that costs something")
            self._click_world(x, y)

    # the warehouse, as acetrainer.store.Vault
    def store(self):
        return Store(self.tab, self.stores[self.tab], True, STORE_AT) if self.window == "store" else None

    def asked(self):
        return self.amount

    def _click_store(self, x, y):
        if self.question is not None:
            return
        x, y = x * self.window_size[0], y * self.window_size[1]
        assert self.amount is None, "clicked beside the question"
        for i in range(4):
            if near((x, y), (STORE_AT[0] + TAB[0] + NEXT_TAB * i, STORE_AT[1] + TAB[1]), 8) and i not in self.locked_tabs:
                self.tab = i
        if near((x, y), [a + b for a, b in zip(BAG_AT, SPI_FIELD)], 8):
            self.amount = "1"

    def _type(self, key):
        """A key while the game asks how much to put in."""
        if key in DIGITS:
            self.amount += str(DIGITS.index(key))
        elif key == 0x0E:
            self.amount = self.amount[:-1]
        elif key == CODES["Enter"]:
            amount, self.amount = int(self.amount), None
            assert amount <= self.spi - FEE - KEEP and self.stores[self.tab] + amount <= MOST, amount
            if self.broken:
                self.broken -= 1
                return
            self.stores[self.tab] += amount
            self.spi -= amount + FEE
        elif key == CODES["Esc"]:
            self.amount = None

    def _under(self, x, y):
        """What is at a place on the screen: the number of a shop, the place of the floor, or None."""
        eye, r, u, f = self._camera()
        width, height = self.window_size
        a, b = (2 * x - 1) * TAN * width / height, (1 - 2 * y) * TAN
        d = [f[i] + a * r[i] + b * u[i] for i in range(3)]
        railing = None                          # its top, where the line of sight last left the floor
        for k in range(1, 800):
            p = [e + v * k * 0.5 for e, v in zip(eye, d)]
            if math.hypot(p[0] - self.npc[0], p[2] - self.npc[1]) < 5 and self.high <= p[1] <= self.high + 18:
                return SHOP
            if any(math.hypot(p[0] - a, p[2] - b) < 4 and self.high <= p[1] <= self.high + 18 for a, b in self.clerks):
                return STORE
            height = floor(p[0], p[2], self.floors)
            if any(math.hypot(p[0] - a, p[2] - b) < 5 and (height or LOW) <= p[1] <= (height or LOW) + 18 for a, b in self.stalls):
                return OTHER
            if any(math.hypot(p[0] - a, p[2] - b) < r and p[1] < (height or LOW) + h for a, b, r, h in self.blocks):
                return None
            if height is None:
                if railing and p[1] < railing:
                    return None                 # such clicks do nothing
            else:
                railing = height + 12
                if p[1] <= height:
                    return p
        return None

    def _click_world(self, x, y):
        p = self._under(x, y)
        if p == SHOP:
            if math.hypot(self.pos[0] - self.npc[0], self.pos[2] - self.npc[1]) < 50:
                self.opens = self.opens or self.t + self.answer
        elif p == STORE:
            if math.dist((self.pos[0], self.pos[2]), min(self.clerks, key=lambda c: math.dist(c, self.pos[::2]))) < 50:
                self.window, self.goal, self.tab, self.amount = "store", None, 0, None
        elif p == OTHER:
            self.window, self.goal = "stall", None
        elif p:
            heading = math.atan2(p[0] - self.pos[0], p[2] - self.pos[2])
            off = abs((heading - self.heading + math.pi) % (2 * math.pi) - math.pi)
            self.lost = self.lost or off > math.radians(180 - self.fragile)
            if not self.lost:
                self.goal, self.heading = (p[0], p[2]), heading

    def tap(self, key):
        super().tap(key)
        if self.inside():
            if self.question is not None:
                assert key == CODES["Esc"], f"answered a question with {key}"
                self.question = self.question if self.sticks else None
            elif self.window == "hub" and self.typing and key in (*KEYS, 0x0E, CODES["Esc"]):
                self.typing = key != CODES["Esc"]
                self.text = self.text[:-1] if key == 0x0E else self.text + KEYS.get(key, "")
            elif self.amount is not None:
                self._type(key)
            elif key == CODES["Esc"] and self.window == "store" and self.leaves_bag:
                self.window = "bag"
            elif key == CODES["I"] and self.window in (None, "bag"):
                self.window = None if self.window else "bag"
            elif key == CODES["Enter"]:
                self.window = {"supply": None, None: "chat"}.get(self.window, self.window)
            elif key == CODES["Esc"] and self.asking:
                self.asking = False
            elif key == CODES["Esc"]:
                self.menus += not self.window
                self.window = self.window if self.window and self.stays else None if self.window else "menu"

    def rebuilt(self, city=CITY):
        """The city since 2026-12-30, or its twin: a round place, flat, with the shops on its edge, as in the map files."""
        x, y, z = SHIFT if city != CITY else (0, 0, 0)
        self.city, self.high = city, 374.0 + y
        self.floors = [(690 + x, 1510 + x, 4690 + z, 5510 + z, self.high, self.high)]
        self.npc = 1467.0 + x, 5226.0 + z
        self.clerks = [(a + x, b + z) for a, b in CLERKS]
        self.arrivals = [(1350.0 + x, 5100.0 + z + d, -90) for d in (0, -60, 60)]
        return self
