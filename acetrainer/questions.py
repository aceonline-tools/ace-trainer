"""Questions the game puts in the middle of its window, such as the summons to a war. While one is open the gear cannot fire.
They are closed with Esc, which is the cross in them. Nothing is ever accepted.

With nothing open, Esc brings up the settings of the game, so it is only pressed while a question is seen in memory.
"""
from __future__ import annotations

import struct

from acetrainer.bag import ESC
from acetrainer.game import GameError, _is_address, is_a, slot
from acetrainer.shop import Shops

WINDOW, WINDOW_SLOT = b".?AVCINFWindow@@\0", 0x11995F0      # in the exe: pointer to what shows the questions
QUESTION = b".?AVCINFMessageBox@@\0"
KIND, QUIT = 64, 61                     # in a question: i32, its kind; this one counts down to the end of the game
LISTS, MOST = (232, 208), 50            # in it: vectors of pointers. The open questions were in the first on 2027-01-01
NOTICED = 0.2                           # seconds a question is open before Esc
GONE = 0.3                              # after a press, until it is clear what it did
AGAIN = 1.0                             # seconds between presses
TRIES = 4                               # presses for one question


class Questions:
    def __init__(self, mem):
        self.mem, self._shops = mem, Shops(mem)
        self._base, self._size = mem.module()
        self.open()

    def open(self):
        """Address of the question on top, or None."""
        window = struct.unpack("<Q", self.mem.read(slot(self.mem, WINDOW_SLOT, WINDOW), 8))[0]
        if not is_a(self.mem, self._base, self._size, window, WINDOW):
            raise GameError("The game's questions are not at their known place.")
        for at in LISTS:
            start, end = struct.unpack("<2Q", self.mem.read(window + at, 16))
            if not _is_address(start) or not 0 < end - start <= MOST * 8 or (end - start) % 8:
                continue
            top = struct.unpack("<Q", self.mem.read(end - 8, 8))[0]
            if is_a(self.mem, self._base, self._size, top, QUESTION):
                return top
        return None

    def leaving(self, question):
        """Whether it is the countdown to the end of the game, which the player has asked for. Esc would take that back."""
        return struct.unpack("<i", self.mem.read(question + KIND, 4))[0] == QUIT

    def covered(self):
        """Whether the settings of the game are open, among others."""
        return self._shops.covered()


class Closer:
    def __init__(self, note):
        self.note, self.closed = note, 0    # closed: how many
        self._clear()
        self.stuck = None                   # the question that Esc does not close

    def _clear(self):
        # look: when to see what a press did
        self.since, self.look, self.due, self.tries, self.behind = None, 0.0, 0.0, 0, False

    def step(self, questions, pad, now):
        """True while a question is in the way."""
        if not pad.in_front():
            return False
        top = questions.open()
        if top is None:
            self.stuck = None
            if not self.tries or now < self.look:
                return False
            if not self.behind and questions.covered() and self.tries <= TRIES:
                # the press came too late and opened the settings instead
                self._press(pad, now)
                return True
            self.closed += 1
            if self.closed == 1:
                self.note("closed a question of the game")
            self._clear()
            return False
        if top == self.stuck:
            return False
        if questions.leaving(top):
            return True                     # no key, and no fire at it
        if self.since is None:
            self.since = now
        if now >= max(self.since + NOTICED, self.due):
            # some do not take Esc: it opened the settings
            passed_on = self.tries and not self.behind and questions.covered()
            if passed_on:
                pad.tap(ESC)
            if passed_on or self.tries >= TRIES:
                self.note("Esc does not close a question of the game")
                pad.beep()
                self.stuck = top
                self._clear()
                return False
            if not self.tries:
                self.behind = questions.covered()       # such as the bag: then that says nothing about the settings
            self._press(pad, now)
        return True

    def _press(self, pad, now):
        self.tries, self.look, self.due = self.tries + 1, now + GONE, now + AGAIN
        pad.tap(ESC)
