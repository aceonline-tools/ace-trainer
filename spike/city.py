"""THROWAWAY SPIKE: records one trip through the city, done by hand. It presses nothing and only reads the game.

    python spike/city.py --id 12345

Start it any time before the trip. It notes, only while you are in the city and the game is in front:
where the character walks, mouse clicks, and the keys I, Enter, Esc and Space. No other key is looked at.
It ends by itself once you are out of the city. F10 ends it early.
"""
import argparse
import json
import math
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from acetrainer.game import GameError, connect     # noqa: E402

CITY = (1051, 1052)
WATCHED = {"left": 0x01, "right": 0x02, "I": 0x49, "Enter": 0x0D, "Esc": 0x1B, "Space": 0x20}
F10 = 0x79
STEP = 4.0              # units between noted places
OUT = 4.0               # seconds on another map before it ends


class Trip:
    """Turns readings into a list of events. No Windows code."""

    def __init__(self, city=CITY):
        self.city, self.events, self.map, self.last = city, [], None, None
        self.began = self.left_at = None

    def in_city(self):
        return self.map in self.city

    def note(self, now, *what):
        if self.began is None:
            self.began = now
        self.events.append([round(now - self.began, 2), *what])

    def state(self, s, now):
        """Returns True when the trip is over."""
        if s.map != self.map:
            self.map, self.last = s.map, None
            self.note(now, "map", s.map)
            self.left_at = None if self.in_city() or self.left_at is None and not self._was_in_city() else now
        place, heading = [round(v, 1) for v in s.pos], round(math.degrees(math.atan2(s.dir[0], s.dir[2])))
        if self.in_city():
            turned = self.last and abs((heading - self.last[1] + 180) % 360 - 180) >= 10
            if self.last is None or math.dist(place, self.last[0]) >= STEP or turned:
                self.last = (place, heading)
                self.note(now, "at", *place, heading)
        elif self.last is None:
            self.last = (place, heading)
            self.note(now, "at", *place, heading)
        return self.left_at is not None and now - self.left_at >= OUT

    def _was_in_city(self):
        return any(e[1] == "map" and e[2] in self.city for e in self.events)

    def unread(self, why, now):
        if not self.events or self.events[-1][1:] != ["unread", why]:
            self.note(now, "unread", why)

    def press(self, name, x, y, now):
        """x, y: share of the game window, 0 to 1."""
        if self.in_city():
            self.note(now, name, *((round(x, 4), round(y, 4)) if name in ("left", "right") else ()))


class Watcher:
    """Looks at the watched keys and the cursor. Presses nothing."""

    def __init__(self):
        import ctypes
        from ctypes import wintypes as w
        self._c, self._w, self._u = ctypes, w, ctypes.WinDLL("user32")
        self._u.GetAsyncKeyState.restype = ctypes.c_short
        self._u.GetForegroundWindow.restype = w.HWND
        self._u.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
        self._u.GetClientRect.argtypes = [w.HWND, ctypes.POINTER(w.RECT)]
        self._u.ScreenToClient.argtypes = [w.HWND, ctypes.POINTER(w.POINT)]
        self._was = {}

    def stop(self):
        return bool(self._u.GetAsyncKeyState(F10) & 0x8000)

    def size(self, pid):
        hwnd = self._front(pid)
        r = self._w.RECT()
        self._u.GetClientRect(hwnd, self._c.byref(r))
        return [r.right, r.bottom] if hwnd else None

    def _front(self, pid):
        hwnd, owner = self._u.GetForegroundWindow(), self._w.DWORD()
        self._u.GetWindowThreadProcessId(hwnd, self._c.byref(owner))
        return hwnd if owner.value == pid else None

    def pressed(self, pid):
        """[(name, x, y)] newly pressed since the last call while the game is in front."""
        out, hwnd = [], self._front(pid)
        for name, code in WATCHED.items():
            value = self._u.GetAsyncKeyState(code)
            down = bool(value & 0x8000)
            if hwnd and (down or value & 1) and not self._was.get(name, True):
                p, r = self._w.POINT(), self._w.RECT()
                self._u.GetCursorPos(self._c.byref(p))
                self._u.ScreenToClient(hwnd, self._c.byref(p))
                self._u.GetClientRect(hwnd, self._c.byref(r))
                x, y = p.x / max(1, r.right), p.y / max(1, r.bottom)
                if 0 <= x <= 1 and 0 <= y <= 1:
                    out.append((name, x, y))
            self._was[name] = down
        return out


def record(ident, trip, watcher, connect=connect, now=time.monotonic, sleep=time.sleep, say=print):
    """Runs until the trip is over or F10. Returns the size of the game window."""
    mem = ship = size = said = None
    read_at = 0.0
    try:
        while not watcher.stop():
            t = now()
            if mem:
                for name, x, y in watcher.pressed(mem.pid):
                    trip.press(name, x, y, t)
                size = watcher.size(mem.pid) or size
            if t >= read_at:
                read_at = t + 0.1
                try:
                    if ship is None:
                        mem, ship = connect(ident)
                    state = ship.read()
                    if state is None:
                        trip.unread(ship.refused, t)
                        if "old place" in ship.refused:
                            mem.close()
                            mem = ship = None
                    elif trip.state(state, t):
                        return size
                except GameError as e:
                    if str(e) != said:
                        said = str(e)
                        say(said)
                    read_at = t + 1.0
                if trip.map is not None and said != trip.map:
                    said = trip.map
                    say(f"Map {said}. " + ("In the city: do the trip now." if trip.in_city() else "Not a city map."))
            sleep(0.01)
        return size
    finally:
        if mem:
            mem.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--id", type=int, required=True, help="character ID")
    args = ap.parse_args()
    if sys.platform != "win32":
        sys.exit("Run this on the Windows PC where the game is.")
    trip = Trip()
    print("Recording by looking only. Play as usual and go through the city by hand. F10 ends it.")
    size = None
    try:
        size = record(args.id, trip, Watcher())
    except KeyboardInterrupt:
        pass
    lines = [json.dumps({"window": size, "events": len(trip.events)})] + [
        " ".join(map(str, e)) for e in trip.events]
    Path("city_report.txt").write_text("\n".join(lines), "utf-8")
    print("\n".join(lines))
    print("\nSaved as city_report.txt. Please send that file or paste the lines above.")


if __name__ == "__main__":
    main()
