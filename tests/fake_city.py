"""A stand-in for the city: stairs, walls, a camera that swings behind the character, windows, an NPC and cards.

Streets, speeds and the places of buttons are those of the trip recorded live on 2026-12-29. The clicking is worked
out from the screen by following the line of sight, not with the app's own shortcuts.
"""
import math

from acetrainer.game import GameError
from acetrainer.bag import ACROSS, ALL, FIRST, Item, Window
from acetrainer.shop import Maps
from acetrainer.state import State
from acetrainer.trip import CODES
from acetrainer.view import View
from tests.fake import FRAME, FakeGame

TRAINING, CITY = 9011, 1051
LOW, HIGH = 303.4, 373.7
FLOORS = [(780, 960, 5190, 5262), (905, 945, 5262, 5412), (890, 1260, 5412, 5560), (1190, 1235, 5560, 5665)]
NPC = (1217.0, 5655.0)
END = (1214.3, HIGH, 5627.0)
TICK, SLOT, ENTRY = (0.4792, 0.5802), (0.38, 0.786), (0.4534, 0.476)     # places of the buttons
WINDOW = (1008, 729)
SHOP, OTHER = 9008, 9282                 # numbers of the NPC's building, and of a shop beside the way
LIST = (320, 314, 594, 490)             # the NPC's list, whose second line is ENTRY
MAPS = [(9015, "Snowbound [BCU]", 100000), (TRAINING, "Cho Phép Auto", 100000)] + [(3000 + i, f"Map {i}", 100 * i) for i in range(26)]
CARD = "Vé Vào Map Cho Phép Auto (3 Tiếng)"
CORNER = 310, 207                       # of the bag window; its first cell is 25, 286 further
TAN = math.tan(math.radians(34))
PITCH, REACH = math.degrees(math.atan2(64, 95)), math.hypot(95, 64)      # the recorded camera: degrees down, distance


def floor(x, z, floors=FLOORS):
    for x0, x1, z0, z1 in floors:
        if x0 <= x <= x1 and z0 <= z <= z1:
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
        self.near = self.zoom = 1.0             # the camera's distance on arrival, as a share of the recorded one
        self.wheel_way, self.drag_gain, self.drags = 1, 0.3, []         # degrees for a pixel
        self.pitch, self.tilt_gain, self.blocks = PITCH, 0.57, []        # blocks: (x, z, radius, height) in the way of clicks and feet
        self.fragile = 0                        # degrees around straight back that take the direction away for good
        self.answer, self.opens = 0.0, None     # seconds until the NPC's window opens, and when it will
        self.unheard = 0                        # double clicks on the map entry that the game will miss
        self.maps_there, self.first, self.chosen = list(MAPS), 0, -1     # the NPC's list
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
        return [(SHOP, (NPC[0], HIGH, NPC[1])), *((OTHER, (x, floor(x, z, self.floors), z)) for x, z in self.stalls)]

    def pointed(self):
        found = self._under(*((v + 1) / 2 for v in self.at))
        return found if isinstance(found, int) else None

    def open(self):
        if not self.shops_work:
            raise GameError("The shops cannot be read.")
        return {"npc": (SHOP, True), "stall": (OTHER, False)}.get(self.window) if self.inside() else None

    def maps(self):
        return Maps(tuple(self.maps_there), LIST, 8, self.first, self.chosen) if self.window == "npc" else None

    def _line(self, x, y):
        """The entry of the NPC's list under a place on the screen, else None."""
        width, height = self.window_size
        x, y = x * width, y * height
        i = self.first + int((y - LIST[1]) // 22)
        return i if LIST[0] <= x <= LIST[2] and LIST[1] <= y < LIST[3] and i < len(self.maps_there) else None

    def wheel(self, notches):
        if self.window == "npc" and self._line(*((v + 1) / 2 for v in self.at)) is not None:
            self.first = min(max(0, len(self.maps_there) - 8), max(0, self.first - notches))
        if self.window == "bag" and self._cell(*((v + 1) / 2 for v in self.at)):
            rows = (max(self.items) - FIRST) // ACROSS + 1
            self.step = min(max(0, rows - self.rows), max(0, self.step - notches))
        elif self.inside() and not self.window:
            self.zoom = min(max(1.0, self.near), max(0.1, self.zoom + 0.06 * notches * self.wheel_way))

    def drag(self, pixels, down=0):
        self.drags += [v for v in (pixels, down) if v]
        if self.inside() and not self.window:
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
        if self.opens and self.t >= self.opens:
            self.window, self.goal, self.opens, self.chosen = "npc", None, None, -1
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

    def click(self, x, y):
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
        elif self.window == "npc":
            line = self._line(x, y)
            if line is None or self.asleep:
                self.asleep = max(0, self.asleep - 1)
                return
            self.chosen = line
            if double and self.unheard:
                self.unheard -= 1
            elif double and self.maps_there[line][0] != TRAINING:
                self.went = self.maps_there[line][0]
            elif double and self.card_ends > self.t:
                self.map, self.window = TRAINING, None
                self.pos, self.dir, self.up = (800.0, 1000.0, 9440.0), (0.0, 0.0, -1.0), (0.0, 1.0, 0.0)
                self.speed, self.rate = 288.0, [0.0, 0.0]
        elif self.window in (None, "chat"):
            self._click_world(x, y)

    def _under(self, x, y):
        """What is at a place on the screen: the number of a shop, the place of the floor, or None."""
        eye, r, u, f = self._camera()
        width, height = self.window_size
        a, b = (2 * x - 1) * TAN * width / height, (1 - 2 * y) * TAN
        d = [f[i] + a * r[i] + b * u[i] for i in range(3)]
        railing = None                          # its top, where the line of sight last left the floor
        for k in range(1, 800):
            p = [e + v * k * 0.5 for e, v in zip(eye, d)]
            if math.hypot(p[0] - NPC[0], p[2] - NPC[1]) < 5 and HIGH <= p[1] <= HIGH + 18:
                return SHOP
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
            if math.hypot(self.pos[0] - NPC[0], self.pos[2] - NPC[1]) < 50:
                self.opens = self.opens or self.t + self.answer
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
            if key == CODES["I"] and self.window in (None, "bag"):
                self.window = None if self.window else "bag"
            elif key == CODES["Enter"]:
                self.window = {"supply": None, None: "chat"}.get(self.window, self.window)
            elif key == CODES["Esc"]:
                self.menus += not self.window
                self.window = None if self.window else "menu"
