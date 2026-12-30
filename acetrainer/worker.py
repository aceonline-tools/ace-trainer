"""The background loop: keeps in touch with the game, and records or flies when asked. No window code."""
from __future__ import annotations

import math
import queue
import threading
import time
from collections import deque
from datetime import datetime
from typing import NamedTuple, Optional

from acetrainer.bag import Bag, card_worn, cards_in, count_of, weapons_in
from acetrainer.farm import BOX, FLYING, KEY_C, Farm, GearReader, SiegeOff, problem
from acetrainer.flight import Flight, Stopped
from acetrainer.game import LANDED, AntiCheatActive, Camera, GameError
from acetrainer.respawn import SAME_SPOT, Respawn, is_dead, pick_route
from acetrainer.route import Recorder, RouteError
from acetrainer.shop import CARD_CITY, POINTS, PRICE, Shops
from acetrainer.streets import CITIES
from acetrainer.threats import Threats
from acetrainer.trip import CityTrip, TripRecorder
from acetrainer.zoom import CHANGED, NORMAL, SEARCHING, Look, Zoom

STEP = 0.05
RETRY = 2.0             # seconds between tries to reach the game
LOOK_AGAIN = 10.0       # seconds between tries to find the game's list of shots, and the bag
COUNT = 2.0             # seconds between looks into the bag, and at the weapons and quick slots
COUNT_FARMING = 0.1     # at the weapons and quick slots while farming
FRONT = 30.0            # seconds to wait for the player to click into the game
UNSEEN = 5.0            # seconds without the ship after which the camera view is left to the game
LIFTS = 5               # presses of C to take off
GAP = 60.0              # seconds the ship may be gone during a flight that is part of the training
HUNTED = 300.0          # seconds of hunting after which earlier deaths no longer count


class Status(NamedTuple):
    mode: str = "idle"                  # idle, recording, learning (a city trip), respawning,
                                        # city, waiting (for the game window), flying, farming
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

    make_watcher(pad) -> something that notes the player's clicks; make_camera(memory) -> the game's camera.
    make_threats(memory, address of the ship) -> what reads the missiles aimed at it.
    make_eye(memory) -> the camera again, for marks(), but found at once or not at all.
    make_bag(memory, address of the ship) -> what reads the bag. make_shops(memory) -> what reads the city's shops.
    make_gear(memory, address of the ship) -> what reads the weapons, skills in use and quick slots.
    make_zoom(pid) -> what changes the camera view. Only made once that is needed.
    """

    def __init__(self, connect, make_pad, hotkeys, make_watcher=None, make_camera=Camera, now=time.monotonic,
                 sleep=time.sleep, make_threats=Threats, make_eye=lambda mem: Camera(mem, quick=True),
                 make_zoom=lambda pid: Zoom(pid).open(), make_bag=Bag, make_shops=Shops,
                 make_gear=GearReader):
        self._make_gear, self._gear, self._gear_at = make_gear, None, 0.0
        self._farm = None                   # farm.Plan: what to do at the spot; None: leave it to the player
        self._make_shops = make_shops
        self._make_bag, self._bag, self._bag_at, self._worn = make_bag, None, 0.0, False
        self._make_zoom, self._zoom, self._restore = make_zoom, None, False
        self._seen_at = 0.0                 # when the ship was last read
        self._make_eye, self._eye, self._eye_at = make_eye, None, 0.0
        self._make_threats, self._threats, self._threats_at = make_threats, None, 0.0
        self._make_watcher, self._make_camera = make_watcher, make_camera
        self._watcher = self._camera = None
        self._camera_at = 0.0
        self._trips, self._city_done = [], False
        self.toured = queue.Queue()         # finished city trips, for the window to save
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
        self._limit, self._plan = 0, (3, False, False)  # returns in a row allowed: now, and (that, use cards, buy them)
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

    def plan(self, limit, use_cards, buy=False):
        """For the next start: at most limit returns in a row, whether to go back in from the city, and whether to buy an
        access card for that when there is none in the bag."""
        self._orders.put(("plan", (limit, use_cards, buy)))

    def farm(self, plan):
        """What to do at the spot, a farm.Plan. None: leave the hunting to the player."""
        self._orders.put(("farm", plan))

    def know(self, trips):
        """The recorded city trips, from old to new."""
        self._orders.put(("trips", list(trips)))

    def learn(self):
        """Start or give up recording a city trip."""
        self._orders.put(("trip", None))

    def restore_view(self):
        """Bring the normal view back although this run did not change it, because the app was killed while farming."""
        self._orders.put(("restore", None))

    def record(self):
        self._orders.put(("record", None))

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
                self._sleep(max(0.005, STEP - (self._now() - began)))
        finally:
            self._drop("Closed.")
            if self._zoom:
                self._zoom.close(wait=1.0)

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
            elif self.status.mode in ("respawning", "city"):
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
            points = count_of(items, POINTS)
        except Exception as e:
            self._bag, self._bag_at, cards, self._worn = None, self._now() + LOOK_AGAIN, None, False
            boxes = weapons = points = None
            if not any(what.startswith("bag:") for _, what in self.log):
                self._note(f"bag: {e}")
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
            elif name == "start":
                self._begin_training()
            elif name == "trips":
                self._trips = value
            elif name == "trip":
                self._begin_learning()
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
        state, (limit, go, buy) = self.status.state, self._plan
        if not self._trips:
            go = False
        self._buy = go and buy
        if state.map in CITIES and (not go or self._no_card(state)):
            return self._set(text=f"You are in the city and {self._missing_card(state) if go else 'access cards are off'}. "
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
        self._set(watching=True, returns=0, going_back=go, good=None, text="Starting.")
        self._pad.bring()
        if state.hp <= 0 or state.map in CITIES:
            return                              # _work goes on from here
        if self._farm and self._at_spot(state):
            return                              # here, too
        if math.dist(state.pos, self._route.points[-1]) <= SAME_SPOT:
            return self._set(text="You are at your spot. Hunt as you like.")
        self._start_flight(self._route, FRONT)

    def _at_spot(self, state):
        """The height does not count, as the ground can be far below the spot."""
        spot = self._route and self._route.points[-1]
        return (bool(spot) and state.map == self._route.map
                and math.hypot(state.pos[0] - spot[0], state.pos[2] - spot[2]) <= SAME_SPOT)

    def _begin_farm(self):
        self._handed_over, self._gear_at = self._now(), 0.0
        self._job = Farm(self._farm, self._now(), self._note, lambda: self._bag)
        self._set(mode="farming", text="Landing.", good=None)

    def _leave_farm(self, why):
        """Something else has to be done now."""
        if self.status.mode == "farming":
            self._finish(why, None)

    def _no_card(self, state):
        """There is none to use in this city, and none can be bought."""
        return self.status.cards == 0 and not self._worn and bool(self._missing_card(state))

    def _missing_card(self, state):
        """Why none can be bought, or an empty text."""
        none, points = "there is no access card in the bag", self.status.points
        if not self._buy:
            return none
        if state.map != CARD_CITY:
            return f"{none}, and the app can only buy one in city {CARD_CITY}"
        return "" if (points or 0) >= PRICE else f"{none}, and {points or 0} SP Points are too few to buy one"

    def _begin_city(self, state):
        """In the city, with access cards to use."""
        self._city_done = True
        trips = [t for t in self._trips if t.city == state.map]
        problem = (f"No trip is recorded for city {state.map}. Record one with F7." if not trips
                   else "Choose a route on the training map first." if not self._route or self._route.map in CITIES
                   else "")
        if problem:
            self._pad.beep()
            self._note(problem)
            return self._set(text=problem, good=False)
        self._pad.beep()
        try:
            shops = self._make_shops(self._mem)
        except GameError as e:
            shops = None
            self._note(f"shops: {e} The recorded clicks are used instead")
        self._job = CityTrip(trips, self._route.map, self._bag, self._now(), self._note, shops, self._buy)
        self._set(mode="city", good=None)

    def _city(self, state):
        text = self._job.step(state, self._view(), self._pad, self._now())
        if text is not None:
            return self._set(text=text)
        self.walk = self._job.trace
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

    def _begin_learning(self):
        if self.status.mode == "learning":
            return self._finish("The city trip was not saved.", None)
        if self.status.mode != "idle":
            return
        if not self.status.connected or self.status.state.map not in CITIES:
            return self._set(text="Record this in the city, right after you arrive there.", good=False)
        self._pad.bring()
        size = self._pad.size()
        if not size:
            return self._set(text="Click into the game first, then press F7.", good=False)
        self._job, self._watcher = TripRecorder(tuple(size)), self._make_watcher(self._pad)
        self._city_done = True                  # the player is doing it by hand now
        self._set(mode="learning", good=None, text="Go back in as usual. It saves by itself on the training map. "
                                                   "F7 gives up.")

    def _learn(self, state):
        presses, view = self._watcher.take(), self._view()
        for at, name, x, y in presses:
            self._job.press(at, name, x, y, view)
        try:
            trip = self._job.add(state, self._now())
        except RouteError as e:
            return self._finish(str(e), False)
        if trip and not any(a[4] for a in trip.npc):
            return self._finish("The game's camera could not be read, so the trip was not saved. "
                                "Please send Copy report.", False)
        if trip:
            self.toured.put(trip)
            self._note(f"recorded a trip in city {trip.city}: from {[round(v) for v in trip.way[0]]} "
                       f"to {[round(v) for v in trip.way[-1]]}, {len(trip.arrival)}+{len(trip.npc)} actions")
            return self._finish(f"Saved a trip through city {trip.city}.", True)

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
        self._job = Recorder()
        self._set(mode="recording", text="Fly to your spot, then press F8 again.", good=None)

    def _finish_recording(self):
        recorder, self._job = self._job, None
        try:
            route = recorder.finish(f"Map {recorder.map}, {datetime.now():%d %b %H:%M}")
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
        if self._watcher:
            self._watcher.close()
            self._watcher = None
        if self._pad:
            self._pad.release()
        if isinstance(job, Flight) and self.status.mode == "flying" and centre:
            job.let_go()
        if isinstance(job, Flight) and job.trace:
            self.report = {"route": job.route, "trace": job.trace, "ended": text}
        if isinstance(job, CityTrip):
            self.walk = job.trace
        if isinstance(job, (Flight, Respawn, CityTrip)):
            self._handed_over = self._now()
            self._note(text)
            if isinstance(job, CityTrip) and good is False and self._pad:
                self._pad.beep()
        if isinstance(job, Farm):               # its time counts as hunting, from when it began
            self._note(f"farming ended after {self._now() - self._handed_over:.0f} s, "
                       f"{job.killed} mobs killed, {job.boxes_used} ammo boxes used, {job.unlocks} times another target: {text}")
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
            if self.status.mode in ("respawning", "city"):      # the game may replace the ship; look for it again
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
        self._gear, self._gear_at = None, 0.0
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
                and self.status.mode in ("idle", "waiting", "farming"):
            self._leave_farm("The gear died.")
            self._begin_return(state)
        if state.map not in CITIES:
            self._city_done = False
        elif not self._city_done and self.status.mode in ("idle", "waiting", "farming"):
            self._leave_farm("Pushed to the city.")
            if self.status.going_back and not self._no_card(state):
                self._begin_city(state)
            elif self.status.watching or self.status.going_back:
                self._city_done = True
                why = self._missing_card(state) if self.status.going_back else "access cards are off"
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
        mode = self.status.mode
        if mode == "city":
            self._city(state)
        elif mode == "learning":
            self._learn(state)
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
            self._set(text=f"{self._job.length:,.0f} m so far. Press F8 at your spot.")
        elif mode == "waiting":
            if self._pad.in_front():
                self._take_off(state)
            elif self._now() - self._began > self._patience:
                self._finish("The game window never came to the front.", False)
        elif mode == "flying":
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
                text = self._job.step(state, self.status.gear, self.status.boxes, self._pad, self._now(),
                                      self.status.weapons)
                view = self.status.view
                self._set(text=text if view in ("", CHANGED, SEARCHING) else f"{text} {view}")
            except (Stopped, GameError) as e:
                self._end_training(str(e))
