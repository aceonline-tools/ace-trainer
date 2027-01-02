"""Going back in from the city: supply panel, access card, walk, warp shop."""
from __future__ import annotations

from acetrainer.bag import UseCard, UsePortal, count_of
from acetrainer.farm import SiegeOff
from acetrainer.flight import Stopped
from acetrainer.game import GameError
from acetrainer.lookout import Lookout
from acetrainer.shop import POINTS, PRICE, Buy, Warp
from acetrainer.store import LEAST, STORES, Deposit, Enter, Vault
from acetrainer.streets import CITIES, Streets, flat
from acetrainer.walker import Blocked, Walker

COUNTDOWN = 10.0        # seconds to cancel, and for the city to load
LOADING = 20.0          # seconds for the map to change after the last click
REPEAT = 5.0            # but after these, the NPC and the map are clicked again from the same place
REPEATS = 2             # times, before it walks away and comes back
PORTING = 40.0          # seconds from the use of the portal item to the city
STORING = 240.0         # seconds for the way to the warehouse, and again for what is done there
VISITS = 3              # times it comes to the warehouse
MISSING = 60.0          # seconds the game may be unreadable meanwhile
BLIND = 15.0            # seconds the camera may be unreadable
UNREAD = 10.0           # seconds the shops and windows of the city may be unreadable
SETTLE = 1.0            # seconds on the new map before flying
TRIES = 3               # at the NPC with every click in its window
MISSES = 6              # times the warp shop cannot be clicked or does not work
NEAR_NPC = 40.0         # the NPC can be clicked from here
BACK = 20               # street points (100 m) to go back and return, so it is seen whether one can walk
JOINTS = 3              # ways to reach the known streets from an unknown place
CLOSE = 20.0            # this near to the end of the way, the NPC can be clicked and its window may be open
FEW = 3                 # clicks without effect where it is known that one can walk, so something covers them
ESCAPES = 4             # presses of Esc in one place
CLOSING = 0.8           # seconds for a window of the game to close after Esc
SUPPLIED = 0.5, 1.0     # seconds before and after Enter, which accepts the supply panel like its tick (told by the user)
CODES = {"I": 0x17, "Enter": 0x1C, "Esc": 0x01}
BY_HAND = "Walk a little by hand, then press Home."


class Portal:
    """From the ground of the training map to the city, with the portal item."""

    def __init__(self, bag, now, note):
        self.bag, self.note, self.off, self.using, self.until = bag, note, SiegeOff(now), None, None
        self.seen_at = now

    def missing(self, now):
        if now - self.seen_at > MISSING:
            raise Stopped("The game could not be read any more after the portal.")

    def step(self, gear, pad, now):
        """What to show. The map changes once it worked. Raises Stopped."""
        self.seen_at = now
        if self.until is not None:
            if now > self.until:
                raise Stopped("The portal item did not lead to the city.")
            return "Waiting for the city."
        if not pad.in_front():
            self.using = None
            return "Click into the game."
        if gear is None or not self.off.step(gear, pad, now):
            return "Leaving for the city."
        self.using = self.using or UsePortal(self.bag, now, self.note)
        try:
            result = self.using.step(pad, now)
        except GameError as e:
            if not pad.in_front():
                return "Click into the game."
            raise Stopped(str(e))
        if result == "used":
            self.until = now + PORTING
        elif result:
            raise Stopped("There is no portal item in the bag." if result == "none" else "The portal item could not be used.")
        return "Using a portal to the city."


class CityTrip:
    """From the arrival in the city to the training map, perhaps by way of the warehouse."""

    def __init__(self, city, roads, target, bag, make_shops, now, note=lambda text: None, buy=False, store=None,
                 make_vault=Vault):
        """roads: the known ways of this city. bag: a Bag, or None if it cannot be read. make_shops() -> Shops.
        buy: buy an access card when there is none in the bag. store: the ways to the warehouse, to put SPI there first.
        make_vault(shops, bag) -> what reads the warehouse. Afterwards stored is "done", "full" or "failed".
        """
        self.store, self.make_vault, self.storing, self.stored, self.visits = store, make_vault, False, "", 0
        self.buy, self.buying, self.bought = buy, None, False
        self.city, self.target, self.bag, self.note = city, target, bag, note
        self.make_shops, self.shops, self.warp, self.unread_at = make_shops, None, None, None
        self.streets, self.lookout = Streets(roads), Lookout(note)
        self.go, self.seen_at, self.doing = now + COUNTDOWN, now, self._count
        self.viewed_at = now
        self.walker = self.arrived_at = self.using = None
        self.tries = self.misses = self.repeats = self.closed = 0
        self.covers, self.clear_at = 0, now              # presses of Esc for a window that is open, when it should be closed
        self.avoid, self.legs = [], []
        self.stuck_at, self.stuck, self.escapes = None, 0, 0
        self.card_used, self.walked = "", False      # card_used: "used", or "worn" if one was running already
        self.called, self.trace, self.lame = False, [], False       # trace: every click of the walking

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
        if state.map != self.city:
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
        if self.storing and now > self.store_until:
            return self._leave_store(now, "failed", "it takes too long")
        try:
            text, self.unread_at = self.doing(state, view, pad, now), None
            return text
        except Stopped as e:
            if not self.storing:
                raise
            return self._leave_store(now, "failed", str(e))     # the way back to the training map does not depend on it
        except GameError as e:
            if not pad.in_front():              # the window went away just now
                self.unread_at = None
                return "Click into the game."
            self.unread_at = now if self.unread_at is None else self.unread_at
            if now - self.unread_at > UNREAD and self.storing:
                return self._leave_store(now, "failed", str(e))
            if now - self.unread_at > UNREAD:
                raise Stopped(f"The city cannot be read, so nothing is clicked there. {e}")
            return "Waiting for the city."

    def _count(self, state, view, pad, now):
        if now < self.go:
            if self.bag:
                try:
                    self.bag.window()           # finding it can take a while, so it begins early
                except GameError:
                    pass
            return f"In the city. Using the next access card in {self.go - now:.0f} s. End cancels."
        self.shops = self.make_shops()
        self.note(f"arrived in {CITIES[state.map]} at {[round(v) for v in state.pos]}")
        self.go, self.doing = now + SUPPLIED[0], self._supply
        return "Supply panel."

    def _supply(self, state, view, pad, now):
        if now >= self.go:
            pad.tap(CODES["Enter"])
            self.go, self.doing = now + SUPPLIED[1], self._supplied
        return "Supply panel."

    def _supplied(self, state, view, pad, now):
        if now >= self.go and not self._covered(pad, now):
            self._go_to_store(state, now) if self.store else self._use_card(now)
        return "Supply panel."

    def _go_to_store(self, state, now):
        self.storing, self.home, self.streets = True, self.streets, Streets(self.store)
        self.store_until = now + STORING
        self._walk_to_npc(state, now)

    def _enter(self, state, view, pad, now):
        result = self.entering.step(state, view, pad, now)
        if result == "open":
            self.store_until = now + STORING            # the deposit ends by itself, and is not to be cut off
            self.deposit, self.doing = Deposit(self.make_vault(self.shops, self.bag), now, self.note), self._deposit
        elif result:
            self.visits += 1
            self.note(f"visit {self.visits}: no clerk of the warehouse can be clicked from here")
            if self.visits >= VISITS:
                return self._leave_store(now, "failed", "the warehouse was not reached")
            self._come_again(now)               # the players in front of it will have moved
        return "Opening the warehouse."

    def _deposit(self, state, view, pad, now):
        try:
            result = self.deposit.step(pad, now)
        except GameError as e:
            if not pad.in_front():
                raise
            return self._leave_store(now, "failed", str(e))
        if result:
            full = result == "done" and self.deposit.room < LEAST
            return self._leave_store(now, "full" if full else result, f"{self.deposit.moved:,} SPI put into the warehouses")
        return "Putting SPI into the warehouses."

    def _leave_store(self, now, result, why):
        self.note(f"warehouse: {why}")
        self.storing, self.stored, self.streets, self.legs, self.avoid = False, result, self.home, [], []
        self.lookout.walk()
        self.go, self.doing = now, self._left
        return "Leaving the warehouse."

    def _left(self, state, view, pad, now):
        """Close what is open, then go on as after any arrival."""
        opened = self.shops.open()
        if opened and now >= self.clear_at:
            if self.covers >= ESCAPES:
                raise Stopped("The warehouse does not close. Close it, then start again.")
            self.covers, self.clear_at = self.covers + 1, now + CLOSING
            pad.tap(CODES["Esc"])
        elif not opened and not self._covered(pad, now):
            self._use_card(now)
        return "Leaving the warehouse."

    def _covered(self, pad, now):
        """A window of the game would take the clicks, and some have buttons that cost something: closes it.
        True while there is one."""
        if now < self.clear_at:
            return True
        if self.shops.open() or not self.shops.covered():
            self.covers = 0
            return False
        if self.covers >= ESCAPES:
            raise Stopped("A window of the game stays open in front of the city. Close it, then start again.")
        self.covers, self.clear_at = self.covers + 1, now + CLOSING
        self.note("a window of the game is open, closing it")
        pad.tap(CODES["Esc"])
        return True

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
            self._go_shopping(now)
            return "Buying an access card."
        if result:
            self.note({"used": "used an access card", "worn": "an access card is running already"}.get(
                result, "could not use the access card"))
            self.card_used = "" if result == "failed" else result
            self._open_map(now) if self.walked else self._walk_to_npc(state, now)
        return "Using an access card."

    def _go_shopping(self, now):
        points = count_of(self.bag.items(), POINTS)
        if points < PRICE:
            raise Stopped(f"There is no access card left in the bag, and {points} SP Points are too few to buy one.")
        self.note("no access card in the bag, buying one")
        self.unsold = 0
        self.buying, self.doing = Buy(self.shops, self.bag, now, self.note), self._shop

    def _shop(self, state, view, pad, now):
        """Buy one card with the `Cửa Hàng` button, from wherever it is."""
        try:
            result = self.buying.step(pad, now)
        except GameError as e:
            if not pad.in_front():
                raise
            raise Stopped((f"The game was told to buy an access card, look whether it came. {e}" if self.buying.told
                           else f"No access card was bought. {e}"))
        if result == "bought":
            self.bought = True
            self._use_card(now)
        elif result:
            self.unsold += 1
            if self.unsold >= TRIES:
                raise Stopped(f"Could not buy an access card in {TRIES} tries.")
            self.buying = Buy(self.shops, self.bag, now + 1.0, self.note)
        return "Buying an access card."

    def _come_again(self, now):
        """Go back a little and return to the NPC. If that works, no window is open."""
        last = self.streets.points[max(self.streets.start, self.streets.goal - BACK):]     # all on one road
        self.legs = [last]
        self.walker, self.doing = Walker(last[::-1], now, self.trace, lookout=self.lookout, patience=FEW), self._walk

    def _walk_to_npc(self, state, now, patience=None):
        points = self.streets.way_from(state.pos, self.avoid)
        self.legs = []
        if points is None:
            raise Stopped(f"No known street can be reached from {[round(v) for v in state.pos]} in {CITIES[state.map]}. "
                          f"{BY_HAND}")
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
                raise Stopped(f"The character is stuck at {here} in {CITIES[state.map]}. {BY_HAND}")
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
            raise Stopped(f"The character is stuck at {here} in {CITIES[state.map]}. {BY_HAND}")
        self._walk_to_npc(state, now)

    def _shop_open(self, state, pad, now):
        """A click for walking may have opened a shop. True if so; it is used, or closed."""
        opened = self.shops.open()
        if not opened or self.closed >= ESCAPES:
            return False
        right = opened[0] in STORES if self.storing else opened[1]
        if right and not self.legs and flat(state.pos, self.streets.points[self.streets.goal]) <= NEAR_NPC:
            self.note("it is open already")
            self._use(now)
        else:
            self.closed += 1
            self.note(f"shop {opened[0]} was opened on the way, closing it")
            pad.tap(CODES["Esc"])
            self._walk_to_npc(state, now)
        return True

    def _walk(self, state, view, pad, now):
        to = "warehouse" if self.storing else "warp shop"
        if self._shop_open(state, pad, now):
            return f"Walking to the {to}."
        if self._covered(pad, now):
            return "Closing a window of the game."
        w = self.walker
        lost = not any(state.dir)
        if lost and not self.lame:
            self.lame = True
            self.note(f"the game has lost the character's direction at {[round(v) for v in state.pos]}, so it is invisible")
        if lost and flat(state.pos, self.streets.points[self.streets.goal]) <= NEAR_NPC:
            # It may not be able to walk, but it can click the NPC.
            self.legs = []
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
                    self.note(f"at the {to} after {w.clicks} clicks, {[round(v) for v in state.pos]}"
                              + (", its window may be open already" if w.short else ""))
                    self._use(now)
        except Blocked:
            if lost:
                raise Stopped("The game has lost the character's direction, so it is invisible and cannot walk. "
                              "Leave the city or log in again.")
            self._blocked(state, pad, now)
        return f"Walking to the {to}, {w.left[w.at]:.0f} m left."

    def _use(self, now):
        if self.storing:
            self.entering, self.doing = Enter(self.shops, STORES, self.lookout, now, self.note), self._enter
            return
        self.walked = True
        self._open_map(now) if self.card_used else self._use_card(now)

    def _open_map(self, now):
        self.warp, self.doing = Warp(self.shops, self.target, self.streets.points[self.streets.goal], now, self.note), self._warp

    def _warp(self, state, view, pad, now):
        if self._covered(pad, now):
            return "Closing a window of the game."
        result = self.warp.step(view, pad, now)
        if result == "done":
            self.go, self.doing = now + (REPEAT if self.repeats < REPEATS else LOADING), self._load
        elif result:
            self.misses += 1
            self.note(f"miss {self.misses}: " + ("no part of the warp shop can be clicked from here" if result == "unseen"
                                                 else "the warp shop did not work"))
            if self.misses >= MISSES:
                raise Stopped(f"The warp shop could not be used in {MISSES} tries. {BY_HAND}")
            self.lookout.other()
            self._leave(pad, now)
        return f"At the NPC, try {self.tries + 1} of {TRIES}."

    def _leave(self, pad, now):
        """Come again, with no shop open if that can be known."""
        try:
            if self.shops.open():
                pad.tap(CODES["Esc"])
        except GameError:
            if not pad.in_front():
                raise
        self._come_again(now)

    def _load(self, state, view, pad, now):
        if now >= self.go and self.repeats < REPEATS:
            self.repeats += 1                   # works whether the NPC's window is open or not
            self.note("the map did not change, clicking again from here")
            self._open_map(now)
        elif now >= self.go:
            self.tries, self.repeats = self.tries + 1, 0
            if self.card_used == "worn":        # perhaps it had just run out
                self.card_used = ""
            self.note(f"try {self.tries}: the map did not change")
            if self.tries >= TRIES:
                raise Stopped(f"Could not enter the training map in {TRIES} tries.")
            self._leave(pad, now)               # whether the NPC's window is open shows on the way
        return "Waiting for the training map."
