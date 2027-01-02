"""The background loop: keeps in touch with the game, and records or flies when asked. No window code."""
from __future__ import annotations

import math
import queue
import threading
import time
from collections import deque
from datetime import datetime
from typing import NamedTuple, Optional

from acetrainer.bag import PORTAL, Bag, card_worn, cards_in, count_of, weapons_in, wp_in
from acetrainer.farm import BOX, FLYING, KEY_C, Farm, GearReader, SiegeOff, problem
from acetrainer.flight import Flight, Stopped
from acetrainer.game import LANDED, AntiCheatActive, Camera, GameError
from acetrainer.respawn import SAME_SPOT, Respawn, is_dead, pick_route
from acetrainer.route import Recorder, RouteError, continues
from acetrainer.prey import Field
from acetrainer.questions import Closer, Questions
from acetrainer.shop import POINTS, PRICE, Shops
from acetrainer.store import FULL, Vault
from acetrainer.streets import CITIES, STORE_WAYS, WAYS
from acetrainer.threats import Threats
from acetrainer.trip import CityTrip, Portal
from acetrainer.zoom import CHANGED, NORMAL, SEARCHING, Look, Zoom

STEP = 0.05
QUICK = 0.004           # seconds between looks at the timers of the weapons while farming
RETRY = 2.0             # seconds between tries to reach the game
LOOK_AGAIN = 10.0       # seconds between tries to find the game's list of shots, and the bag
COUNT = 2.0             # seconds between looks into the bag, and at the weapons and quick slots
COUNT_FARMING = 0.1     # at the weapons and quick slots while farming
FRONT = 30.0            # seconds to wait for the player to click into the game
UNSEEN = 5.0            # seconds without the ship after which the camera view is left to the game
LIFTS = 5               # presses of C to take off
AT_EXACT = 150.0        # metres from an exact end that count as being there. For other routes it is SAME_SPOT
LIFT = 100.0            # metres above a landed gear for the end of a route: C lands from less than 180 m
GAP = 60.0              # seconds the ship may be gone during a flight that is part of the training
STORE_AGAIN = 3600.0    # seconds until the next try to put SPI into the warehouse, after one that failed
HUNTED = 300.0          # seconds of hunting after which earlier deaths no longer count


class Status(NamedTuple):
    mode: str = "idle"                  # idle, recording, respawning,
                                        # leaving (with the portal item), city, waiting (for the game window), flying, farming
    connected: bool = False
    game: str = "Enter your character ID."
    state: Optional[object] = None
    text: str = ""                      # what is going on, or how the last thing ended
    good: Optional[bool] = None         # True or False once something ended well or badly
    watching: bool = False              # training is on: returns by itself after a death
    returns: int = 0                    # returns in a row so far
    going_back: bool = False            # goes back in from the city by itself, with an access card
    cards: Optional[int] = None         # access cards in the bag; None: not known
    points: Optional[int] = None        # SP Points in the bag, which buy them
    spi: Optional[int] = None           # the money in the bag; None: not known
    wp: Optional[int] = None            # the WP in the boxes in the bag; None: not known
    started: Optional[float] = None     # when training was started last, as time.time() gives it
    spi_won: int = 0                    # while farming, since then
    wp_won: int = 0
    portals: Optional[int] = None       # portal items in the bag; None: not known
    card_worn: bool = False             # one is in use
    boxes: Optional[int] = None         # ammo boxes in the bag; None: not known
    weapons: Optional[tuple] = None     # bag.Item, the weapons in the bag that are not worn; None: not known
    gear: Optional[object] = None       # farm.Gear: weapons, skills in use, quick slots; None: not known
    missiles: tuple = ()                # threats.Missile, the most urgent first
    view: str = ""                      # what there is to say about the changed camera view


class Mark(NamedTuple):
    """The missiles of one attacker, for a label at the game's own mark of it."""
    x: float                            # share of the game window
    y: float
    out: Optional[tuple]                # which way the game's arrow points on the screen; None: the attacker is in view
    count: int
    away: float                         # of the most urgent one
    seconds: Optional[float]


class Worker:
    """connect(ident) -> (memory, ship); make_pad(pid) -> Pad; hotkeys() -> names pressed since the last call.

    make_camera(memory) -> the game's camera.
    make_threats(memory, address of the ship) -> what reads the missiles aimed at it.
    make_eye(memory) -> the camera again, for marks(), but found at once or not at all.
    make_bag(memory, address of the ship) -> what reads the bag. make_shops(memory) -> what reads the city's shops.
    make_gear(memory, address of the ship) -> what reads the weapons, skills in use and quick slots.
    make_field(memory, address of the ship) -> what reads the mobs around.
    make_questions(memory) -> what sees the questions in the middle of the game window.
    make_vault(what reads the shops, what reads the bag) -> what reads the warehouse.
    make_zoom(pid) -> what changes the camera view. Only made once that is needed.
    """

    def __init__(self, connect, make_pad, hotkeys, make_camera=Camera, now=time.monotonic,
                 sleep=time.sleep, make_threats=Threats, make_eye=lambda mem: Camera(mem, quick=True),
                 make_zoom=lambda pid: Zoom(pid).open(), make_bag=Bag, make_shops=Shops,
                 make_gear=GearReader, make_field=Field, make_questions=Questions, make_vault=Vault):
        self._make_vault = make_vault
        self._make_questions, self._questions, self._questions_at = make_questions, None, 0.0
        self._closer = Closer(self._note)
        self._make_field, self._field, self._field_at = make_field, None, 0.0
        self._make_gear, self._gear, self._gear_at = make_gear, None, 0.0
        self._farm = None                   # farm.Plan: what to do at the spot; None: leave it to the player
        self._make_shops = make_shops
        self._make_bag, self._bag, self._bag_at, self._worn = make_bag, None, 0.0, False
        self._had = None                        # the SPI and WP at the last look, if that was while farming
        self._make_zoom, self._zoom, self._restore = make_zoom, None, False
        self._seen_at = 0.0                 # when the ship was last read
        self._make_eye, self._eye, self._eye_at = make_eye, None, 0.0
        self._make_threats, self._threats, self._threats_at = make_threats, None, 0.0
        self._make_camera, self._camera = make_camera, None
        self._camera_at = 0.0
        self._city_done = False
        self.ways, self.store_ways = WAYS, STORE_WAYS
        self._store = self._stores_full = False     # whether to take SPI to the warehouse; whether nothing fits there any more
        self._store_at = 0.0                # not before this
        self._connect, self._make_pad, self._hotkeys, self._now, self._sleep = connect, make_pad, hotkeys, now, sleep
        self.status = Status()
        self.recorded = queue.Queue()       # finished routes, for the window to save
        self.report = {}                    # the last flight, for Copy report
        self.walk = []                      # every click of the last walk in a city, too
        self._orders = queue.Queue()
        self._ident = self._route = self._mem = self._ship = self._pad = None
        self._job, self._routes = None, []
        self._retry_at = self._began = 0.0
        self._patience = FRONT
        self._limit = 0                     # returns in a row allowed: now
        self._plan = 3, False, False, False     # for the next start: that, use cards, buy them, take SPI to the warehouse
        self._buy = False                       # for the next start. _buy: buy them now
        self._handed_over = None            # when the last flight or respawn ended
        self._broken_off = None             # (route, until when): a flight that ended because the ship was gone
        self._death_done = False            # this death has been dealt with, whatever came of it
        self.log = deque(maxlen=60)         # (time, what happened), for Copy report
        self._quit = threading.Event()
        self._thread = None

    # from the window
    def open(self):
        self._thread = threading.Thread(target=self._run, name="worker", daemon=True)
        self._thread.start()

    def close(self):
        """Stop and release everything. Safe to call more than once."""
        self._quit.set()
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(3)

    def set_ident(self, ident):
        self._orders.put(("ident", ident))

    def choose(self, route, routes=()):
        """The route to the training spot, and all routes, for a return after death."""
        self._orders.put(("route", (route, list(routes))))

    def plan(self, limit, use_cards, buy=False, store=False):
        """For the next start: at most limit returns in a row, whether to go back in from the city, whether to buy an access
        card for that when there is none in the bag, and whether to take SPI to the warehouse when the bag is nearly full."""
        self._orders.put(("plan", (limit, use_cards, buy, store)))

    def farm(self, plan):
        """What to do at the spot, a farm.Plan. None: leave the hunting to the player."""
        self._orders.put(("farm", plan))

    def restore_view(self):
        """Bring the normal view back although this run did not change it, because the app was killed while farming."""
        self._orders.put(("restore", None))

    def record(self):
        self._orders.put(("record", None))

    def move_spot(self):
        """Make a new route from the chosen one, which ends where the ship is now."""
        self._orders.put(("spot", None))

    def start(self):
        """Start training: fly to the spot, return after each death, go back in when the time runs out."""
        self._orders.put(("start", None))

    def stop(self):
        self._orders.put(("stop", None))

    def area(self):
        """Where the inside of the game window is on the screen, or None if it is not in front."""
        pad = self._pad
        return pad.area() if pad else None

    def marks(self):
        """A Mark for each attacker with missiles in the air, the most urgent first. None: the camera is not known.

        For the window's thread, more often than the loop runs, so that the labels follow when the view turns.
        """
        missiles, eye = self.status.missiles, self._eye
        if not missiles:
            return []
        try:
            view = eye.read() if eye else None
        except Exception:                       # the game was closed just now
            view = None
        if view is None:
            self._eye = None                    # perhaps replaced after a map change, so it is looked for again
            return None
        fired = {}
        for m in missiles:
            fired.setdefault(m.by, []).append(m)
        placed = ((view.arrow(ms[0].at), ms) for ms in fired.values())
        return [Mark(*at, len(ms), ms[0].away, ms[0].seconds) for at, ms in placed if at]

    # the loop
    def _run(self):
        try:
            while not self._quit.is_set():
                began = self._now()
                self.step()
                self._pause(began + STEP)
        finally:
            self._drop("Closed.")
            if self._zoom:
                self._zoom.close(wait=1.0)

    def _pause(self, until):
        """Wait for the next step. While farming, the triggers are worked meanwhile."""
        while True:
            quick = self.status.mode == "farming" and self._gear is not None
            if quick:
                try:
                    self._job.pull(self._gear.timer, self._pad, self._now())
                except Exception as e:          # as in step()
                    self._finish(f"Stopped by an error: {e}", False)
                    self._disconnect(f"Error: {e}")
            left = until - self._now()
            self._sleep(max(0.004, min(left, QUICK) if quick else left))
            if self._now() >= until:
                return

    def step(self):
        try:
            self._take_orders()
            state = self._read()
            self._look_for_missiles(state)
            self._hold_view(state)
            self._look_into_bag(state)
            self._look_at_gear(state)
            if state:
                self._work(state)
            elif self.status.mode in ("respawning", "leaving", "city"):
                self._job.missing(self._now())
        except Stopped as e:
            self._finish(str(e), False)
        except Exception as e:                  # whatever happens, nothing stays pressed
            self._finish(f"Stopped by an error: {e}", False)
            self._disconnect(f"Error: {e}")

    def _look_for_missiles(self, state):
        """Only for showing them. Whatever goes wrong here must not disturb a flight."""
        missiles = ()
        if state and state.hp > 0 and state.map not in CITIES and self._now() >= self._threats_at:
            try:
                if self._threats is None:
                    self._threats = self._make_threats(self._mem, self._ship.address)
                missiles = self._threats.read(state, self._now())
            except Exception as e:
                self._threats, self._threats_at = None, self._now() + LOOK_AGAIN
                if not any(what.startswith("missiles:") for _, what in self.log):
                    self._note(f"missiles: {e}")
        if missiles and self._eye is None and self._now() >= self._eye_at:
            try:
                self._eye = self._make_eye(self._mem)
                if not any(what.startswith("arrows: attacker") for _, what in self.log):
                    self._note(f"arrows: attacker known for {sum(m.known for m in missiles)} of {len(missiles)}")
            except Exception as e:
                self._eye_at = self._now() + LOOK_AGAIN
                if not any(what.startswith("arrows:") for _, what in self.log):
                    self._note(f"arrows: {e}")
        if missiles != self.status.missiles:
            self._set(missiles=missiles)

    def _count_won(self, state, spi, wp):
        """Add what came in since the last look, if the gear was farming at both: fees and the warehouse do not count then,
        nor does a bag that is still being filled after a change of the map."""
        had, self._had = self._had, None
        if self.status.mode != "farming" or state.map in CITIES or spi is None or wp is None:
            return
        self._had = spi, wp
        if had and (spi > had[0] or wp > had[1]):
            self._set(spi_won=self.status.spi_won + max(0, spi - had[0]), wp_won=self.status.wp_won + max(0, wp - had[1]))

    def _look_into_bag(self, state):
        """How many access cards there are. Like the missiles, trouble with it must not disturb a flight."""
        if not state or self._now() < self._bag_at:
            return
        self._bag_at = self._now() + COUNT
        try:
            if self._bag is None:
                self._bag = self._make_bag(self._mem, self._ship.address)
            items = self._bag.items()
            cards, self._worn = len(cards_in(items)), card_worn(items)
            boxes, weapons = sum(i.count for i in items if i.number == BOX), weapons_in(items)
            points, portals, wp = count_of(items, POINTS), count_of(items, PORTAL), wp_in(items)
        except Exception as e:
            self._bag, self._bag_at, cards, self._worn = None, self._now() + LOOK_AGAIN, None, False
            boxes = weapons = points = portals = wp = None
            if not any(what.startswith("bag:") for _, what in self.log):
                self._note(f"bag: {e}")
        try:
            spi = self._bag.spi() if self._bag else None
        except Exception as e:
            spi = None
            if not any(what.startswith("SPI:") for _, what in self.log):
                self._note(f"SPI: {e}")
        self._count_won(state, spi, wp)
        s = self.status
        if (spi, wp, portals) != (s.spi, s.wp, s.portals):
            self._set(spi=spi, wp=wp, portals=portals)
        s = self.status
        if (cards, self._worn, boxes, weapons, points) != (s.cards, s.card_worn, s.boxes, s.weapons, s.points):
            self._set(cards=cards, card_worn=self._worn, boxes=boxes, weapons=weapons, points=points)

    def _look_at_gear(self, state):
        """The weapons, skills in use and quick slots. Like the bag, trouble with it must not disturb a flight."""
        if not state or self._now() < self._gear_at:
            return
        farming = self.status.mode in ("farming", "waiting")
        self._gear_at = self._now() + (COUNT_FARMING if farming else COUNT)
        try:
            if self._gear is None:
                self._gear = self._make_gear(self._mem, self._ship.address)
            gear = self._gear.read()
        except Exception as e:
            self._gear, self._gear_at, gear = None, self._now() + (COUNT if farming else LOOK_AGAIN), None
            if not any(what.startswith("gear:") for _, what in self.log):
                self._note(f"gear: {e}")
        if gear != self.status.gear:
            self._set(gear=gear)

    def _hold_view(self, state):
        """Pass the wanted camera view on. In the city it is the game's own, as walking there needs it."""
        if self._zoom and self._mem and self._zoom.pid != self._mem.pid:        # another game by now
            self._zoom.close()
            self._zoom = None
        look, city = self._wanted_view(), state is not None and state.map in CITIES
        if self._zoom is None and state and (look != NORMAL or self._restore):
            self._zoom = self._make_zoom(self._mem.pid)
        if self._zoom:
            if self._restore and state:
                self._zoom.reset()
                self._restore = False
            self._seen_at = self._now() if state else self._seen_at
            gone = city or self._now() - self._seen_at > UNSEEN
            self._zoom.hold(NORMAL if gone else look, flying=state is not None and not city)
        said = self._zoom.status if self._zoom else ""
        if said != self.status.view:
            self._set(view=said)

    def _wanted_view(self):
        """Far away while firing from the ground, as everything around the gear is then in the middle."""
        if self.status.mode == "farming" and self._job.landed:
            return Look(distance=self._job.plan.distance)       # the angle cannot be changed there
        return NORMAL

    def _take_orders(self):
        orders = []
        while not self._orders.empty():
            orders.append(self._orders.get())
        in_game = self._pad is not None and bool(self._pad.in_front())
        # F8 and Home pressed in another program are not meant for this one. End always counts.
        orders += [(name, None) for name in self._hotkeys() if in_game or name == "stop"]
        for name, value in sorted(orders, key=lambda o: o[0] == "stop"):       # stop has the last word
            if name == "ident":
                if value != self._ident or not self._ship:
                    self._ident = value
                    self._drop("Looking for your ship...")
            elif name == "route":
                self._route, self._routes = value
            elif name == "record":
                self._finish_recording() if self.status.mode == "recording" else self._begin_recording()
            elif name == "spot":
                self._move_spot()
            elif name == "start":
                self._begin_training()
            elif name == "restore":
                self._restore = True
            elif name == "farm":
                self._farm = value
            elif name == "plan":
                self._plan = value
            elif name == "stop":
                self._stop_everything()

    def _set(self, **values):
        self.status = self.status._replace(**values)

    def _note(self, text):
        self.log.append((self._now(), text))

    def _note_unread(self, why):
        if not self.log or not self.log[-1][1].startswith("cannot read"):       # once, not 20 times a second
            self._note(f"cannot read the ship: {why}")

    def _stop_everything(self):
        training = self.status.watching or self.status.going_back
        self._finish_recording() if self.status.mode == "recording" else self._finish("Stopped.", None, centre=True)
        if training:
            self._set(watching=False, going_back=False, text="Stopped.", good=None)

    def _end_training(self, why):
        """It cannot go on without the player."""
        self._finish(why, False)
        self._note(why)
        self._pad.beep()
        self._set(watching=False, going_back=False, text=why, good=False)

    def _begin_training(self):
        if self.status.mode != "idle":
            return
        if not self.status.connected:
            return self._set(text="Not in the game yet.", good=False)
        if not self._route:
            return self._set(text="Record a route first.", good=False)
        state, (limit, go, buy, store) = self.status.state, self._plan
        self._buy, self._store, self._stores_full, self._store_at = go and buy, go and store, False, 0.0
        if not self._route.suits(state.nation):
            return self._set(text=f"This route is for {self._route.nation}, but your character is {state.nation}.", good=False)
        if state.map in CITIES and (not go or self._no_card()):
            return self._set(text=f"You are in the city and {self._missing_card() if go else 'access cards are off'}. "
                                  "Go to the training map, "
                                  "then press Home.", good=False)
        if state.map not in CITIES and state.map != self._route.map:
            return self._set(text=f"This route is for map {self._route.map}, but you are on map {state.map}.",
                             good=False)
        trouble = self._farm and self.status.gear and problem(self._farm, self.status.gear, self.status.weapons)
        if trouble:                             # better now than at the end of the flight
            return self._set(text=trouble, good=False)
        self._limit, self._death_done, self._city_done = limit, False, False
        self._note(f"training started on map {state.map}, {self.status.cards if go else 'no'} cards"
                   + (f", may buy with {self.status.points} SP Points" if self._buy else ""))
        self._had = None
        self._set(watching=True, returns=0, going_back=go, good=None, text="Starting.", started=time.time(), spi_won=0,
                  wp_won=0)
        self._pad.bring()
        if state.hp <= 0 or state.map in CITIES:
            return                              # _work goes on from here
        if self._farm and self._at_spot(state):
            return                              # here, too
        if math.dist(state.pos, self._route.points[-1]) <= self._near():
            return self._set(text="You are at your spot. Hunt as you like.")
        self._start_flight(self._route, FRONT)

    def _at_spot(self, state):
        """The height does not count, as the ground can be far below the spot."""
        spot = self._route and self._route.points[-1]
        return (bool(spot) and state.map == self._route.map
                and math.hypot(state.pos[0] - spot[0], state.pos[2] - spot[2]) <= self._near())

    def _near(self):
        return AT_EXACT if self._route.exact else SAME_SPOT

    def _begin_farm(self):
        self._handed_over, self._gear_at = self._now(), 0.0
        self._job = Farm(self._farm, self._now(), self._note, lambda: self._bag, self._mobs_around)
        self._set(mode="farming", text="Landing.", good=None)

    def _mobs_around(self):
        """The prey.Field, or None. Farming goes on without it."""
        if self._field is None and self._mem and self._now() >= self._field_at:
            self._field_at = self._now() + LOOK_AGAIN
            try:
                self._field = self._make_field(self._mem, self._ship.address)
            except Exception as e:
                if not any(what.startswith("mobs:") for _, what in self.log):
                    self._note(f"mobs: {e}")
        return self._field

    def _question(self):
        """True while a question of the game is in the way, such as a summons. It is being closed then. Without what sees them,
        everything else goes on."""
        if self._now() < self._questions_at:
            return False
        try:
            if self._questions is None:
                self._questions = self._make_questions(self._mem)
            return self._closer.step(self._questions, self._pad, self._now())
        except Exception as e:
            self._questions, self._questions_at = None, self._now() + LOOK_AGAIN
            if not any(what.startswith("questions:") for _, what in self.log):
                self._note(f"questions: {e}")
            return False

    def _leave_farm(self, why):
        """Something else has to be done now."""
        if self.status.mode in ("farming", "leaving"):
            self._finish(why, None)

    def _no_card(self):
        """There is none to use, and none can be bought."""
        return self.status.cards == 0 and not self._worn and bool(self._missing_card())

    def _missing_card(self):
        """Why none can be bought, or an empty text."""
        none, points = "there is no access card in the bag", self.status.points
        if not self._buy:
            return none
        return "" if (points or 0) >= PRICE else f"{none}, and {points or 0} SP Points are too few to buy one"

    def _begin_city(self, state):
        """In the city, with access cards to use."""
        self._city_done = True
        self._pad.beep()
        if not self._route or self._route.map in CITIES:
            text = "Choose a route on the training map first."
            self._note(text)
            return self._set(text=text, good=False)
        self._job = CityTrip(state.map, self.ways[state.map], self._route.map, self._bag, lambda: self._make_shops(self._mem),
                             self._now(), self._note, self._buy, self.store_ways[state.map] if self._store_due() else None,
                             self._make_vault)
        self._set(mode="city", good=None)

    def _store_due(self):
        """Whether it is time to take SPI to the warehouse."""
        return self._store and not self._stores_full and (self.status.spi or 0) >= FULL and self._now() >= self._store_at

    def _leave_for_store(self):
        """Use the portal item, if there is one."""
        self._leave_farm("The bag is nearly full of SPI.")
        if not self.status.portals:
            self._store_failed("there is no portal item in the bag")
            return
        self._pad.beep()
        self._job = Portal(self._bag, self._now(), self._note)
        self._set(mode="leaving", good=None, text="Leaving for the city.")

    def _store_failed(self, why):
        self._store_at = self._now() + STORE_AGAIN
        self._note(f"SPI was not taken to the warehouse: {why}")
        self._pad.beep()

    def _city(self, state):
        text = self._job.step(state, self._view(), self._pad, self._now())
        if text is not None:
            return self._set(text=text)
        self.walk = self._job.trace
        if self._job.stored == "failed":
            self._store_failed("see above")
        elif self._job.stored == "full":
            self._stores_full = True
            self._note("all warehouses are full of SPI, so farming goes on for the items only")
            self._pad.beep()
        self._note(f"on map {state.map} at {[round(v) for v in state.pos]}, {self.status.cards} cards left")
        self._start_flight(pick_route(self._route, self._routes, state), float("inf"))

    def _view(self):
        """The camera now, or None. Looks for it again, but not all the time."""
        try:
            if self._camera is None and self._now() >= self._camera_at:
                self._camera_at = self._now() + RETRY
                self._camera = self._make_camera(self._mem)
            view = self._camera.read() if self._camera else None
        except GameError as e:
            self._note_unread(str(e))
            return None
        if view is None:
            self._camera = None
        return view

    def _begin_return(self, state):
        """The gear is dead and nothing else is going on."""
        self._death_done = True
        returns = self.status.returns
        if self._handed_over is not None and self._now() - self._handed_over >= HUNTED:
            returns = 0
        self._note(f"died at {[round(v) for v in state.pos]}, map {state.map}")
        if returns >= self._limit:
            return self._end_training(f"The gear died again after {returns} returns in a row, so training stopped.")
        if not pick_route(self._route, self._routes, state):
            self._pad.beep()
            return self._set(text=f"The gear died, but the chosen route is not for map {state.map}.", good=False)
        self._job = Respawn(self._now())
        self._set(mode="respawning", good=None, returns=returns + 1)

    def _fly_back(self, state):
        """The gear is alive again."""
        route = pick_route(self._route, self._routes, state)
        self._note(f"alive at {[round(v) for v in state.pos]}, map {state.map}, Esc pressed {self._job.presses} times")
        if not route:
            return self._finish(f"The gear came back on map {state.map}, but the route is for another map.", False)
        self._start_flight(route, float("inf"))

    def _begin_recording(self):
        if self.status.mode != "idle":
            return
        if not self.status.connected:
            return self._set(text="Not in the game yet.", good=False)
        self._pad.bring()
        after = self._route if self.status.state and continues(self._route, self.status.state) else None
        self._job = Recorder(after)
        self._set(mode="recording", good=None, text=self._recording_text())

    def _recording_text(self):
        old, far = self._job.after, f"{self._job.length:,.0f} m so far. " if self._job.length else ""
        return (f"{far}This makes “{old.name}” longer. Fly to the new spot, then press F8 again." if old
                else f"{far}Press F8 at your spot." if far else "Fly to your spot, then press F8 again.")

    def _move_spot(self):
        if self.status.mode != "idle":
            return
        state, old = self.status.state, self._route
        trouble = ("Not in the game yet." if not self.status.connected or not state
                   else "Press End first, then move the spot." if self.status.watching
                   else "Record a route first." if not old
                   else f"This route is for map {old.map}, but you are on map {state.map}." if state.map != old.map
                   else "The gear is dead." if state.hp <= 0 else "")
        if trouble:
            return self._set(text=trouble, good=False)
        x, y, z = state.pos
        landed = state.phase == LANDED or state.phase == FLYING and self.status.gear and self.status.gear.on_ground
        try:
            route = old.ending_at((x, y + LIFT if landed else y, z), self._new_name(old.map, "new spot"))
        except RouteError as e:
            return self._set(text=str(e), good=False)
        self.recorded.put(route)
        self._note(f"moved the spot to {[round(v) for v in route.points[-1]]}, {route.last():.0f} m straight at the end")
        self._pad.beep()
        self._set(text=f"Saved as a new route of {route.length:,.0f} m that ends here. Its last {route.last():,.0f} m are a "
                       "straight line: look that no hill is in between.", good=True)

    @staticmethod
    def _new_name(number, what=""):
        return f"Map {number}, {datetime.now():%d %b %H:%M}" + (f", {what}" if what else "")

    def _finish_recording(self):
        recorder, self._job = self._job, None
        try:
            route = recorder.finish(self._new_name(recorder.map, "longer" if recorder.after else ""))
        except RouteError as e:
            return self._set(mode="idle", text=str(e), good=False)
        self.recorded.put(route)
        self._set(mode="idle", text=f"Saved a route of {route.length:,.0f} m.", good=True)

    def _start_flight(self, route, patience):
        self._job, self._patience = Flight(route, self._pad), patience
        self._began, self._gear_at, self._lifts, self._lift_at = self._now(), 0.0, 0, 0.0
        self._siege_off = SiegeOff(self._now())
        self._set(mode="waiting", text="Click into the game.", good=None)

    def _take_off(self, state):
        """Fly, but first leave the ground if the gear is still on it, for example after farming was stopped."""
        gear = self.status.gear
        if self._now() < self._lift_at or state.phase not in (FLYING, LANDED):
            return self._set(text="Taking off.")
        if not (gear and gear.on_ground):
            return self._set(mode="flying")
        self._set(text="Taking off.")
        try:
            if not self._siege_off.step(gear, self._pad, self._now()):
                return
            if self._lifts >= LIFTS:
                raise Stopped("The gear does not take off.")
            self._lifts, self._lift_at = self._lifts + 1, self._now() + 1.5
            self._pad.tap(KEY_C)
        except GameError:
            pass                                # the window went to the back just now; there is another try
        except Stopped as e:                    # nor will it later, so do not look as if something was going on
            self._finish(str(e), False)
            self._pad.beep()
            self._set(watching=False, going_back=False, text=str(e), good=False)

    def _finish(self, text, good, centre=False):
        """End whatever is going on, with everything released."""
        job, self._job = self._job, None
        if self._pad:
            self._pad.release()
        if isinstance(job, Flight) and self.status.mode == "flying" and centre:
            job.let_go()
        if isinstance(job, Flight) and job.trace:
            self.report = {"route": job.route, "trace": job.trace, "ended": text}
        if isinstance(job, CityTrip):
            self.walk = job.trace
        if isinstance(job, (Flight, Respawn, Portal, CityTrip)):
            self._handed_over = self._now()
            self._note(text)
            if isinstance(job, CityTrip) and good is False and self._pad:
                self._pad.beep()
        if isinstance(job, Farm):               # its time counts as hunting, from when it began
            self._note(f"farming ended after {self._now() - self._handed_over:.0f} s, "
                       f"{job.killed} mobs killed, {job.boxes_used} ammo boxes used, {job.unlocks + job.hunt.turns} times another target"
                       + (f" {job.hunt.why}, {job.hunt.won} won and {job.hunt.lost} lost to others" if job.hunt.turns else "")
                       + f": {text}")
            if self._pad and self._pad.in_front():
                self._pad.cursor(0, 0)          # otherwise a ship still in the air would go on turning
        if self.status.mode != "idle":
            self._set(mode="idle", text=text, good=good)

    def _read(self):
        if self._ident is None:
            return None
        if self._ship:
            state = self._ship.read()
            if state:
                self._set(connected=True, game="Connected", state=state)
                return state
            self._note_unread(getattr(self._ship, "refused", ""))
            if self.status.mode in ("respawning", "leaving", "city"):       # the game may replace the ship; look for it again
                self._disconnect("Looking for your ship...")
                self._retry_at = 0.0
            else:
                flight = self._job.route if self.status.watching and isinstance(self._job, Flight) else None
                self._drop("Lost the ship (map change, or you left the game).")
                if flight:                      # else keep it: the ship may be lost again before it is back
                    self._broken_off = flight, self._now() + GAP
        if self._now() >= self._retry_at:
            try:
                self._mem, self._ship = self._connect(self._ident)
                self._pad = self._make_pad(self._mem.pid)
            except AntiCheatActive as e:
                if self._zoom:
                    self._zoom.close()
                    self._zoom = None
                self._finish(str(e), False)
                self._disconnect(str(e))
                self._retry_at = float("inf")           # not asked again until the ID is set again
            except GameError as e:
                self._disconnect(str(e))
        return None

    def _disconnect(self, why):
        if self._mem:
            self._mem.close()
        self._mem = self._ship = self._pad = self._camera = self._threats = self._eye = self._bag = None
        self._gear, self._gear_at, self._field, self._field_at = None, 0.0, None, 0.0
        self._questions, self._questions_at = None, 0.0
        self._retry_at, self._camera_at, self._threats_at, self._eye_at = self._now() + RETRY, 0.0, 0.0, 0.0
        self._bag_at = 0.0
        self._set(connected=False, game=why, state=None)

    def _drop(self, why):
        self._finish(why, False)
        self._disconnect(why)
        self._retry_at = 0.0

    def _work(self, state):
        if state.hp > 0:
            self._death_done = False
        if self.status.watching and is_dead(state) and not self._death_done \
                and self.status.mode in ("idle", "waiting", "farming", "leaving"):
            self._leave_farm("The gear died.")
            self._begin_return(state)
        if state.map not in CITIES:
            self._city_done = False
        elif not self._city_done and self.status.mode in ("idle", "waiting", "farming", "leaving"):
            self._leave_farm("In the city." if self.status.mode == "leaving" else "Pushed to the city.")
            if self.status.going_back and not self._no_card():
                self._begin_city(state)
            elif self.status.watching or self.status.going_back:
                self._city_done = True
                why = self._missing_card() if self.status.going_back else "access cards are off"
                self._end_training(f"You are in the city and {why}, so training stopped.")
        if self._broken_off:
            (route, until), self._broken_off = self._broken_off, None
            if (self.status.watching and self.status.mode == "idle" and state.hp > 0 and state.map == route.map
                    and self._now() <= until):
                self._note("the ship is back, flying on")
                self._start_flight(route, float("inf"))
        if (self._farm and self.status.watching and self.status.mode == "idle" and state.hp > 0
                and self._at_spot(state)):
            self._begin_farm()
        if self.status.mode == "farming" and self._job.landed and self._store_due() and not self._no_card():
            self._leave_for_store()
        mode = self.status.mode
        if mode == "city":
            self._city(state)
        elif mode == "leaving":
            try:
                self._set(text=self._job.step(self.status.gear, self._pad, self._now()))
            except Stopped as e:                # farming begins again in the next step
                self._finish(str(e), None)
                self._store_failed(str(e))
        elif mode == "respawning":
            text = self._job.step(state, self._now(), self._pad)
            if text is None:
                self._fly_back(state)
            else:
                self._set(text=f"The gear died. {text}")
        elif mode == "recording":
            try:
                self._job.add(state)
            except RouteError as e:
                return self._finish(str(e), False)
            self._set(text=self._recording_text())
        elif mode == "waiting":
            if self._pad.in_front():
                self._take_off(state)
            elif self._now() - self._began > self._patience:
                self._finish("The game window never came to the front.", False)
        elif mode == "flying":
            self._question()                    # the flight goes on meanwhile
            try:
                self._job.step(state, self._now())
            except Stopped as e:
                return self._finish(str(e), e.arrived)
            except GameError as e:
                return self._finish(str(e), False)
            if self._job.circling and self._farm and self.status.watching:
                self._finish("Arrived.", True)
                self._begin_farm()
            elif self._job.circling:
                self._set(text="Flying a small circle. Move the mouse to take over.", good=True)
            else:
                self._set(text=f"{self._job.way:,.0f} of {self._job.route.length:,.0f} m, "
                               f"{self._job.off:.0f} m off the route.")
        elif mode == "farming":
            try:
                if state.map != self._route.map:
                    raise Stopped(f"You are on map {state.map} now, so farming stopped.")
                if state.hp > 0 and self._question():
                    self._job.hold_fire(self._pad)
                    return self._set(text="Closing a question of the game.")
                text = self._job.step(state, self.status.gear, self.status.boxes, self._pad, self._now(),
                                      self.status.weapons)
                view = self.status.view
                self._set(text=text if view in ("", CHANGED, SEARCHING) else f"{text} {view}")
            except (Stopped, GameError) as e:
                self._end_training(str(e))
