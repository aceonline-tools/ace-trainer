"""Recording a city trip done by hand, and repeating it: supply panel, access card, walk, NPC."""
from __future__ import annotations

import math

from acetrainer.bag import UseCard, count_of
from acetrainer.flight import Stopped
from acetrainer.game import GameError
from acetrainer.lookout import Lookout, heading, wrap
from acetrainer.pad import on_popup
from acetrainer.route import RouteError
from acetrainer.shop import CARD_CITY, CARD_SHOP, POINTS, PRICE, Buy, Warp
from acetrainer.streets import BELOW, CITIES, DOWN, UP, Streets, Trip, flat
from acetrainer.walker import Blocked, Walker

COUNTDOWN = 10.0        # seconds to cancel, and for the city to load
LOADING = 20.0          # seconds for the map to change after the last click
REPEAT = 5.0            # but after these, the NPC and the map are clicked again from the same place
REPEATS = 2             # times, before it walks away and comes back
OPENING = 2.0           # seconds for the NPC's window to open, at least: the server has to answer first
MISSING = 60.0          # seconds the game may be unreadable meanwhile
BLIND = 15.0            # seconds the camera may be unreadable
SETTLE = 1.0            # seconds on the new map before flying
TRIES = 3               # at the NPC with every click in its window
MISSES = 6              # clicks that hit something else
HEIGHTS = (0.5, 1.0, 0.1)       # where on the recorded line of sight the NPC is taken to be, in each try
WALKED = 4.0            # a click that moves the character this far hit the ground
JUMPED = 60.0           # moved this far at once: it is on the way to the other map
NEAR_NPC = 40.0         # the NPC can be clicked from here
TALL = 12.0             # an NPC is hit somewhere from the ground up to this height
TURNED = 10.0           # degrees sideways from the recorded line of sight to the NPC: the camera stands differently
BACK = 20               # street points (100 m) to go back and return, so the camera has time to turn as recorded
JOINTS = 3              # ways to reach the known streets from an unknown place
CLOSE = 20.0            # this near to the end of the way, the NPC can be clicked and its window may be open
FEW = 3                 # clicks without effect where it is known that one can walk, so something covers them
ESCAPES = 4             # presses of Esc in one place
SHORT, LONG = 1.0, 3.0  # pauses are kept between these, except inside a double click
CODES = {"I": 0x17, "Enter": 0x1C, "Esc": 0x01}
SUPPLY = [(0.0, "Enter", 0.5, 0.5, None)]       # accepts the supply panel, like its tick (told by the user)


# --- recording

class TripRecorder:
    """Collects what the player does from the arrival in the city until the training map."""

    def __init__(self, window):
        self.window, self.city, self.places, self.presses = window, None, [], []

    def press(self, now, name, x, y, view=None):
        self.presses.append((now, name, x, y, view))

    def add(self, state, now):
        """Returns the finished Trip once the player has left the city, else None."""
        if self.city is None:
            if state.map not in CITIES:
                raise RouteError("Record this in the city, right after you arrive there.")
            self.city = state.map
        if state.map in CITIES and state.map != self.city:
            raise RouteError("You went to the other city, so the recording was thrown away.")
        if state.map == self.city:
            self.places.append((now, state.pos))
            return None
        return self._finish()

    def _moved(self, since, until):
        inside = [p for t, p in self.places if since <= t <= until]
        return flat(inside[0], inside[-1]) if len(inside) > 1 else 0.0

    def _finish(self):
        walking = [b[0] for a, b in zip(self.places, self.places[1:])
                   if flat(a[1], b[1]) > 20 * max(0.01, b[0] - a[0])]
        first, last = (walking[0], walking[-1]) if walking else (math.inf, -math.inf)
        actions = [p for p in self.presses if p[1] != "right"
                   and not (p[1] == "left" and self._moved(p[0] + 0.1, p[0] + 0.5) > WALKED)]
        arrival = [p for p in actions if p[0] < first]
        last -= 0.2                                     # a click on the NPC also ends a walk
        npc = [p for p in actions if p[0] > last and p[0] >= first] if walking else []
        if not npc:
            raise RouteError("There was no walk to the NPC with clicks at its end, so nothing was saved.")
        way = []
        for t, p in self.places:
            if not way or flat(p, way[-1]) >= 3:
                way.append(p)
        if flat(self.places[-1][1], way[-1]) > 0.5:
            way.append(self.places[-1][1])
        return Trip(self.city, self.window, way, self._pauses(arrival, True), _useful(self._pauses(npc, False)))

    def _pauses(self, presses, arriving):
        """arriving: everything before the walk, where no click is on the NPC."""
        out, before, window = [], None, False
        for t, name, x, y, view in presses:
            pause = t - before if before is not None else 0.0
            place = None
            if name == "left" and not window and not arriving:           # nothing is open, so this is a click on the NPC itself
                place, window = self._place(t, x, y, view), True
            elif name == "I":
                window = not window
            elif name == "Esc":
                window = False
            out.append((round(pause, 2), name, round(x, 4), round(y, 4), place))
            before = t
        return out

    def _place(self, t, x, y, view):
        if view is None:
            return None
        me = min(self.places, key=lambda p: abs(p[0] - t))[1]
        low, high = view.on_ground(x, y, me[1]), view.on_ground(x, y, me[1] + TALL)
        if low and high and flat(low, me) < 120:
            return low + high
        far = math.dist(view.eye(), me)
        return tuple(e + (far + more) * d for more in (50, 20) for e, d in zip(view.eye(), view.ray(x, y)))


def _useful(actions):
    """Without windows that were opened and closed again with nothing clicked in them."""
    out = []
    for a in actions:
        opened = out and (out[-1][1] == "I" or out[-1][4])
        if opened and (a[1] == "Esc" or a[1] == "I" == out[-1][1]):
            out.pop()
        else:
            out.append(a)
    return out


def _card_part(named):
    """The items from the I key until the inventory is closed again. named: [(name, item)]."""
    out, inside = [], False
    for name, item in named:
        if inside or name == "I":
            out.append((name, item))
        if name == "I":
            inside = not inside
        elif name == "Esc":
            inside = False
    return out


def without_card(actions):
    skip = {id(a) for _, a in _card_part([(a[1], a) for a in actions])}
    return [a for a in actions if id(a) not in skip]


# --- repeating

class Player:
    """Repeats recorded clicks and keys. step() gives None while busy, then "done", "walked" or "unseen"."""

    def __init__(self, actions, now, height=0.5, strict=False, level=False):
        """strict: the camera has to look at the NPC from the recorded side, level: and as steeply."""
        self.actions, self.height, self.i, self.strict, self.level = actions, height, 0, strict, level
        self.due, self.open = now + 0.5, False
        self.stood = self.spot = None           # where it stood, and where the NPC was clicked

    def off(self, view):
        """Degrees by which the camera has to turn to the right, and further down, to look at the NPC as in the recording.

        The zoom does not matter. The NPC is somewhere on the recorded line of sight, so from elsewhere the place is vague.
        """
        place = next((a[4] for a in self.actions[self.i:] if a[4]), None)
        if not place:
            return 0.0, 0.0
        (low, high), eye = (place[:3], place[3:]), view.eye()
        npc = [a + (b - a) * self.height for a, b in zip(low, high)]
        return (wrap(heading(low[0] - high[0], low[2] - high[2]) - heading(npc[0] - eye[0], npc[2] - eye[2])),
                math.degrees(math.atan2(high[1] - low[1], flat(low, high)) - math.atan2(eye[1] - npc[1], flat(eye, npc))))

    def step(self, state, view, pad, now):
        far = flat(state.pos, self.stood) if self.stood else 0.0
        if far > JUMPED:
            return "done"
        if far > WALKED:
            self.open = False                   # there was no window: the click went to the ground
            return "walked"
        if now < self.due:
            return None
        if self.i >= len(self.actions):
            return "done"
        _, name, x, y, place = self.actions[self.i]
        if name == "left":
            if place and view:
                spot = view.project([a + (b - a) * self.height for a, b in zip(place[:3], place[3:])])
                seen = spot and 0.03 < spot[0] < 0.97 and 0.05 < spot[1] < 0.85 \
                    and not on_popup(spot, pad.size() or (1008, 729))
                aside, down = map(abs, self.off(view))
                if not seen or self.strict and aside > TURNED or self.level and down > TURNED:
                    return "unseen"
                x, y = self.spot = spot
            pad.click(x, y)
            self.stood, self.open = state.pos, True
        else:
            pad.tap(CODES[name])
            self.open = not self.open if name == "I" else False if name == "Esc" else self.open
        self.i += 1
        pause = self.actions[self.i][0] if self.i < len(self.actions) else SHORT
        double = name == "left" and pause < 0.5 and self.i < len(self.actions) and self.actions[self.i][1] == "left"
        self.due = now + (pause if double else min(LONG, max(OPENING if place else SHORT, pause)))
        return None


class CityTrip:
    """From the arrival in the city to the training map. trips: all of this city, from old to new."""

    def __init__(self, trips, target, bag, now, note=lambda text: None, shops=None, buy=False):
        """bag, shops: a Bag and Shops, or None if they cannot be read. Without shops the recorded clicks are repeated.
        buy: get an access card from the shop when there is none in the bag.
        """
        self.buy, self.shopping, self.buying, self.bought = buy, False, None, False
        self.trip, self.trips, self.target, self.bag, self.note = trips[-1], trips, target, bag, note
        self.shops, self.warp = shops, None
        self.streets, self.lookout = Streets(trips), Lookout(note)
        self.go, self.seen_at, self.doing = now + COUNTDOWN, now, self._count
        self.viewed_at = now
        self.player = self.walker = self.arrived_at = self.using = None
        self.tries = self.misses = self.again = self.repeats = self.closed = 0
        self.avoid, self.legs = [], []
        self.stuck_at, self.stuck, self.escapes = None, 0, 0
        self.card_used, self.walked = "", False      # card_used: "used", or "worn" if one was running already
        self.at_npc = _useful(without_card(self.trip.npc))      # the card is found in the bag, not where it was then
        self.called, self.trace, self.lame = False, [], False       # trace: every click of the walking
        self.note(f"{len(trips)} trips, {len(self.streets.left)} street points")

    def missing(self, now):
        if now - self.seen_at > MISSING:
            raise Stopped("The game could not be read any more after the city.")

    def step(self, state, view, pad, now):
        """What to show, or None once on the training map and ready to fly. Raises Stopped."""
        self.seen_at = now
        if state.map not in CITIES:
            if state.map != self.target:
                raise Stopped(f"The city trip ended on map {state.map}, but the route is for map {self.target}.")
            if self.arrived_at is None:
                self.arrived_at = now
            return None if now - self.arrived_at >= SETTLE else "On the training map."
        if state.map != self.trip.city:
            raise Stopped("The character is in the other city now.")
        if self.doing != self._count and not pad.in_front():
            if not self.called:
                self.called = True
                pad.beep()
            return "Click into the game."
        self.called = False
        if view is not None or self.doing == self._count:
            self.viewed_at = now
        elif now - self.viewed_at > BLIND:
            raise Stopped("The game's camera cannot be read, so it cannot walk.")
        else:
            return "Waiting for the camera."
        try:
            return self.doing(state, view, pad, now)
        except GameError:                       # the window went away just now
            return "Click into the game."

    def _count(self, state, view, pad, now):
        if now < self.go:
            if self.bag:
                try:
                    self.bag.window()           # finding it can take a while, so it begins early
                except GameError:
                    pass
            return f"In the city. Using the next access card in {self.go - now:.0f} s. End cancels."
        if not self.shops:
            self._same_size(pad)
        self.note(f"arrived in city {state.map} at {[round(v) for v in state.pos]}")
        self.player = Player(SUPPLY, now)       # whatever the player clicked there
        self.doing = self._supply
        return "Supply panel."

    def _same_size(self, pad):
        """Recorded places on the screen are only right in a window of the same size."""
        if tuple(pad.size() or self.trip.window) != self.trip.window:
            raise Stopped("The game window has another size than when the city trip was recorded "
                          f"({self.trip.window[0]} x {self.trip.window[1]}).")

    def _supply(self, state, view, pad, now):
        if self.player.step(state, view, pad, now):
            self._use_card(now)
        return "Supply panel."

    def _use_card(self, now):
        if self.bag is None:
            raise Stopped("The bag cannot be read, so no access card can be used.")
        self.using, self.doing = UseCard(self.bag, now, self.note), self._wear

    def _wear(self, state, view, pad, now):
        """Use a card, then walk, or go on at the NPC if it is there already. Without a card, buy one first if that is wanted."""
        try:
            result = self.using.step(pad, now)
        except GameError as e:
            if not pad.in_front():
                raise
            raise Stopped(str(e))
        if result == "none":
            if not self.buy or self.bought:
                raise Stopped("There is no access card left in the bag.")
            self._go_shopping(state, now)
            return "Going to buy an access card."
        if result:
            self.note({"used": "used an access card", "worn": "an access card is running already"}.get(
                result, "could not use the access card"))
            self.card_used = "" if result == "failed" else result
            self._open_map(now) if self.walked else self._walk_to_npc(state, now)
        return "Using an access card."

    def _go_shopping(self, state, now):
        """Nothing was used yet, so this is the same as arriving, only with another goal."""
        if not self.shops or self.trip.city != CARD_CITY:
            raise Stopped("There is no access card left in the bag, and none can be bought here.")
        points = count_of(self.bag.items(), POINTS)
        if points < PRICE:
            raise Stopped(f"There is no access card left in the bag, and {points} SP Points are too few to buy one.")
        self.note(f"no access card, going to buy one from {[round(v) for v in state.pos]}")
        self._head_for([*self.trips, BELOW, UP], True)
        self._walk_to_npc(state, now)

    def _head_for(self, ways, shopping):
        self.streets, self.shopping, self.walked = Streets(ways), shopping, False
        self.misses = self.closed = self.again = self.escapes = self.stuck = 0
        self.avoid, self.stuck_at = [], None

    def _shop(self, state, view, pad, now):
        """Buy one card, and go back with it."""
        try:
            result = self.buying.step(view, pad, now)
        except GameError as e:
            if not pad.in_front():
                raise
            raise Stopped(f"No access card was bought. {e}")
        if result == "bought":
            self.bought = True
            self._leave_shop(pad)
            self._head_for([BELOW, DOWN, *self.trips], False)
            self._use_card(now + 1.0)
        elif result:
            self.misses += 1
            self.note(f"miss {self.misses}: " + ("no part of the card shop can be clicked from here" if result == "unseen"
                                                 else "no access card was bought"))
            if self.misses >= TRIES:
                raise Stopped(f"Could not buy an access card in {TRIES} tries.")
            self.lookout.other()
            self._leave_shop(pad)
            self._come_again(now)
        return "Buying an access card."

    def _leave_shop(self, pad):
        if self.shops.open():
            pad.tap(CODES["Esc"])

    def _come_again(self, now):
        """Go back a little and return to the NPC. If that works, no window is open."""
        last = self.streets.points[-1 - min(BACK, self.streets.goal):]
        self.legs = [last]
        self.walker, self.doing = Walker(last[::-1], now, self.trace, lookout=self.lookout, patience=FEW), self._walk

    def _walk_to_npc(self, state, now, patience=None):
        points = self.streets.way_from(state.pos, self.avoid)
        self.legs = []
        if points is None:
            raise Stopped(f"No known street can be reached from {[round(v) for v in state.pos]} in city {state.map}. "
                          "Record a trip from there.")
        self.walker = Walker(points, now, self.trace, lookout=self.lookout, close=CLOSE, patience=patience)
        self.doing = self._walk

    def _blocked(self, state, pad, now):
        """Clicks do nothing here. Esc closes a window that takes them, but without one it opens the game's settings,
        which then take the clicks. So it is pressed only when nothing else explains it, and once more if no click
        works after it."""
        here, w = [round(v) for v in state.pos], self.walker
        self.lookout.other()
        if self.stuck_at is None or flat(state.pos, self.stuck_at) > 3:
            self.stuck_at, self.stuck, self.escapes = state.pos, 0, 0
        self.stuck += 1
        leaving = bool(self.legs)                       # it has just come this way, so there is no wall
        if leaving or self.stuck > 1:
            if self.escapes >= ESCAPES or len(self.avoid) > JOINTS:
                raise Stopped(f"The character is stuck at {here} in city {state.map}. Record a trip from there.")
            self.escapes += 1
            self.note(f"clicks do nothing at {here}, pressing Esc")
            pad.tap(CODES["Esc"])
            if leaving:
                return self._come_again(now)
            if self.escapes % 2:                        # the ways are not to blame, if this helps
                self.avoid = self.avoid[:-1]
                return self._walk_to_npc(state, now, FEW)
        self.note(f"blocked at {here} on the way to {[round(v) for v in w.points[w.at]]}")
        self.avoid.append(w.points[w.at])
        if len(self.avoid) > JOINTS:
            raise Stopped(f"The character is stuck at {here} in city {state.map}. Record a trip from there.")
        self._walk_to_npc(state, now)

    def _shop_open(self, state, pad, now):
        """A click for walking may have opened a shop. True if so; it is used, or closed."""
        try:
            opened = self.shops and self.shops.open()
        except GameError as e:
            self._without_shops(e)
            return False
        if not opened or self.closed >= ESCAPES:
            return False
        wanted = opened[0] == CARD_SHOP if self.shopping else opened[1]
        if wanted and not self.legs and flat(state.pos, self.streets.points[self.streets.goal]) <= NEAR_NPC:
            self.note(f"the {self._goal} is open already")
            self._use(now)
        else:
            self.closed += 1
            self.note(f"shop {opened[0]} was opened on the way, closing it")
            pad.tap(CODES["Esc"])
            self._walk_to_npc(state, now)
        return True

    def _without_shops(self, why):
        if self.shopping:
            raise Stopped(f"No access card was bought. {why}")
        self.note(f"shops: {why} The recorded clicks are used instead")
        self.shops = None

    @property
    def _goal(self):
        return "card shop" if self.shopping else "warp shop"

    def _walk(self, state, view, pad, now):
        if self._shop_open(state, pad, now):
            return f"Walking to the {self._goal}."
        w = self.walker
        lost = not any(state.dir)
        if lost and not self.lame:
            self.lame = True
            self.note(f"the game has lost the character's direction at {[round(v) for v in state.pos]}, so it is invisible")
        if lost and flat(state.pos, self.streets.points[self.streets.goal]) <= NEAR_NPC:
            # It may not be able to walk, but it can click the NPC.
            self.legs, self.again = [], TRIES if self.lookout.stuck else TRIES - 1
            self._use(now)
            return "At the NPC."
        # From above first: the game does not let the camera back while something is behind it.
        if not (self.lookout.rise(view, pad, now) and self.lookout.step_back(state.pos, view, pad, now)):
            return "Moving the camera above the character."
        try:
            if w.step(state, view, pad, now):
                if self.legs:
                    self.walker = Walker(self.legs.pop(0), now, self.trace, -1, self.lookout, CLOSE)
                else:
                    self.note(f"at the {self._goal} after {w.clicks} clicks, {[round(v) for v in state.pos]}"
                              + (", its window may be open already" if w.short else ""))
                    self.again = TRIES if w.short else self.again       # the camera cannot be turned then
                    self._use(now)
        except Blocked:
            if lost:
                raise Stopped("The game has lost the character's direction, so it is invisible and cannot walk. "
                              "Leave the city or log in again.")
            self._blocked(state, pad, now)
        return f"Walking to the {self._goal}, {w.left[w.at]:.0f} m left."

    def _use(self, now):
        if self.shopping:
            self.buying, self.doing = Buy(self.shops, self.bag, self.streets.points[self.streets.goal], now, self.note), self._shop
            return
        self.walked = True
        self._open_map(now) if self.card_used else self._use_card(now)

    def _open_map(self, now):
        if self.shops:
            self.warp, self.doing = Warp(self.shops, self.target, self.trip.way[-1], now, self.note), self._warp
            return
        strict, height = self.again < TRIES, HEIGHTS[(self.tries + self.misses + self.repeats) % len(HEIGHTS)]
        self.player = Player(self.at_npc, now, height, strict, strict and not self.lookout.upright.stuck)
        self.doing = self._npc

    def _warp(self, state, view, pad, now):
        try:
            result = self.warp.step(view, pad, now)
        except GameError as e:
            if pad.in_front():
                self._without_shops(e)
                self._open_map(now)
                return "At the NPC."
            raise
        if result == "done":
            self.go, self.doing = now + (REPEAT if self.repeats < REPEATS else LOADING), self._load
        elif result:
            self.misses += 1
            self.note(f"miss {self.misses}: " + ("no part of the warp shop can be clicked from here" if result == "unseen"
                                                 else "the warp shop did not work"))
            if self.misses >= TRIES:
                self._without_shops("The warp shop cannot be used.")
            self.lookout.other()
            self._leave(pad, now)
        return f"At the NPC, try {self.tries + 1} of {TRIES}."

    def _leave(self, pad, now):
        """Come again, with no shop open if that can be known."""
        try:
            if self.shops and self.shops.open():
                pad.tap(CODES["Esc"])
        except GameError:
            if not pad.in_front():
                raise
        self._come_again(now)

    def _npc(self, state, view, pad, now):
        if not self.player.i:
            self._same_size(pad)
        result = self.player.step(state, view, pad, now)
        if result == "unseen" and self.again < TRIES:
            self.again += 1
            if self.lookout.stuck and abs(self.player.off(view)[0]) > TURNED:
                self.note("the camera stands differently, coming to the NPC again")
                self._come_again(now)
            else:
                self.note("turning the camera to the NPC by {:.0f} degrees, and {:.0f} down".format(*self.player.off(view)))
                self.doing = self._aim
        elif result == "done":
            self.go, self.doing = now + (REPEAT if self.repeats < REPEATS else LOADING), self._load
        elif result == "walked" and self.player.i > 1 and self.repeats < REPEATS:
            self.repeats, self.again = self.repeats + 1, TRIES
            self.note(f"the NPC's window was not open yet, clicking again from here{self._clicked()}")
            self._open_map(now + 1)             # it may open any moment, and then the camera cannot be turned
        elif result:
            self.misses += 1
            self.note(f"miss {self.misses}: the click did not hit the NPC or its window{self._clicked()}")
            if self.misses >= MISSES:
                raise Stopped("The clicks at the NPC keep missing. Record the city trip again.")
            self._walk_to_npc(state, now) if result == "walked" else self._come_again(now)
        return f"At the NPC, try {self.tries + 1} of {TRIES}."

    def _aim(self, state, view, pad, now):
        aside, down = self.player.off(view)
        if self.lookout.turn(aside, view, pad, now, TURNED / 2) and self.lookout.tilt(down, view, pad, now, TURNED / 2):
            self._open_map(now)
        return "Turning the camera to the NPC."

    def _clicked(self):
        """For the report: where the NPC was clicked, and how many of the clicks were made."""
        p = self.player
        if self.shops:
            return ""
        return f" (NPC clicked at {p.spot[0]:.3f} {p.spot[1]:.3f}, click {p.i} of {len(p.actions)})" if p.spot else ""

    def _load(self, state, view, pad, now):
        if now >= self.go and self.repeats < REPEATS:
            self.repeats += 1                   # works whether the NPC's window is open or not
            self.again = min(self.again, TRIES - 1)         # if it is not, the camera may have to be turned first
            self.note(f"the map did not change, clicking again from here{self._clicked()}")
            self._open_map(now)
        elif now >= self.go:
            self.tries, self.repeats = self.tries + 1, 0
            if self.card_used == "worn":        # perhaps it had just run out
                self.card_used = ""
            self.note(f"try {self.tries}: the map did not change{self._clicked()}")
            if self.tries >= TRIES:
                raise Stopped(f"Could not enter the training map in {TRIES} tries.")
            self._leave(pad, now)               # whether the NPC's window is open shows on the way
        return "Waiting for the training map."
