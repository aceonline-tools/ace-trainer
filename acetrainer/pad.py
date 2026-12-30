"""Mouse and keys through normal Windows input, only while the game window is in front. Windows only."""
from __future__ import annotations

import ctypes
import math
import queue
import threading
import time

from acetrainer.game import GameError

HOTKEYS = {"trip": 0x76, "record": 0x77, "start": 0x24, "stop": 0x23, "stop too": 0x79}
# F7, F8, Home, End, F10. The game itself uses F9 (settings) and F10 (a panel in the middle of the window)
WATCHED = {"left": 0x01, "right": 0x02, "I": 0x49, "Enter": 0x0D, "Esc": 0x1B}      # for recording a city trip

BUTTONS = {"left": (0x01, 0x0002, 0x0004), "right": (0x02, 0x0008, 0x0010)}     # key code, press, let go


# The game shows a message there, 352 x 77 pixels, with a button that spends DP. Pixels from the right edge, and from the top
POPUP = 380, 190, 350


def on_popup(spot, size):
    """True if a click there may hit the game's message on the right. spot: shares of the window, size: its pixels."""
    wide, top, bottom = POPUP
    x, y = spot[0] * size[0], spot[1] * size[1]
    return x > size[0] - wide and (top < y < bottom or 0.26 < spot[1] < 0.48)      # in pixels, or in shares: not known


class Pad:
    def __init__(self, pid):
        from ctypes import wintypes as w
        self._w, self.pid, self.down, self.placed, self._window = w, pid, set(), None, None
        self.buttons = set()                # mouse buttons this app keeps down
        self._u = u = ctypes.WinDLL("user32", use_last_error=True)
        u.GetForegroundWindow.restype = w.HWND
        u.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
        u.GetClientRect.argtypes = [w.HWND, ctypes.POINTER(w.RECT)]
        u.ClientToScreen.argtypes = [w.HWND, ctypes.POINTER(w.POINT)]
        u.GetCursorPos.argtypes = [ctypes.POINTER(w.POINT)]
        u.SetForegroundWindow.argtypes = [w.HWND]
        u.GetAsyncKeyState.restype = ctypes.c_short

        class Mouse(ctypes.Structure):
            _fields_ = [("dx", w.LONG), ("dy", w.LONG), ("data", w.DWORD), ("flags", w.DWORD),
                        ("time", w.DWORD), ("extra", ctypes.c_size_t)]

        class Key(ctypes.Structure):
            _fields_ = [("vk", w.WORD), ("scan", w.WORD), ("flags", w.DWORD),
                        ("time", w.DWORD), ("extra", ctypes.c_size_t)]

        class Either(ctypes.Union):
            _fields_ = [("mouse", Mouse), ("key", Key)]

        class Input(ctypes.Structure):
            _fields_ = [("type", w.DWORD), ("u", Either)]

        self._Mouse, self._Key, self._Either, self._Input = Mouse, Key, Either, Input
        u.SendInput.argtypes = [w.UINT, ctypes.POINTER(Input), ctypes.c_int]

    def in_front(self):
        hwnd, pid = self._u.GetForegroundWindow(), self._w.DWORD()
        self._u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value != self.pid:
            return None
        self._window = hwnd
        return hwnd

    def bring(self):
        """Put the game in front, as a click on it would. Works once it has been in front before, else does nothing."""
        if self._window and not self.in_front():
            self._u.SetForegroundWindow(self._window)
            time.sleep(0.15)

    def area(self):
        """Left, top, width and height of the inside of the game window on the screen, or None if not in front."""
        hwnd, r, p = self.in_front(), self._w.RECT(), self._w.POINT()
        if not hwnd or not self._u.GetClientRect(hwnd, ctypes.byref(r)) or not r.right:
            return None
        self._u.ClientToScreen(hwnd, ctypes.byref(p))
        return p.x, p.y, r.right, r.bottom

    def cursor(self, x, y):
        """Place the cursor in the game window: 0,0 is the centre, 1,1 the bottom right corner."""
        hwnd = self.in_front()
        if not hwnd:
            raise GameError("The game window is not in front any more.")
        r, p = self._w.RECT(), self._w.POINT()
        self._u.GetClientRect(hwnd, ctypes.byref(r))
        p.x, p.y = round(r.right / 2 * (1 + x)), round(r.bottom / 2 * (1 + y))
        self._u.ClientToScreen(hwnd, ctypes.byref(p))
        self._u.SetCursorPos(p.x, p.y)
        self.placed = (p.x, p.y)

    def size(self):
        """Width and height of the inside of the game window, or None if it is not in front."""
        hwnd, r = self.in_front(), self._w.RECT()
        if not hwnd:
            return None
        self._u.GetClientRect(hwnd, ctypes.byref(r))
        return r.right, r.bottom

    def click(self, x, y, hold=0.04):
        """Left click. x, y: shares of the game window, 0,0 is the top left corner. hold: seconds the button is down."""
        self.cursor(2 * x - 1, 2 * y - 1)
        time.sleep(0.04)                    # the game first has to see the cursor there
        self._button(0x0002)
        time.sleep(hold)
        self._button(0x0004)

    def wheel(self, notches):
        """Turn the mouse wheel where the cursor is. Above 0 is up, away from the player."""
        self._button(0x0800, notches * 120)

    def drag(self, pixels, down=0):
        """Move the mouse from the middle of the window with the right button down, to the right and down by so much."""
        width, height = self.size() or (0, 0)
        if not width:
            raise GameError("The game window is not in front any more.")
        self.cursor(0, 0)
        time.sleep(0.04)
        self._button(0x0008)
        try:
            time.sleep(0.04)
            steps = max(1, math.ceil(max(abs(pixels), abs(down)) / 20))         # the game may cut off one long movement
            for i in range(1, steps + 1):
                self.cursor(2 * pixels * i / steps / width, 2 * down * i / steps / height)
                time.sleep(0.025)
        finally:
            self._button(0x0010)

    def button(self, name, on):
        """Keep a mouse button down, or let go of it. Pressed again if the player touching the same button ended it."""
        code, press, let_go = BUTTONS[name]
        if on and not (name in self.buttons and self._u.GetAsyncKeyState(code) & 0x8000):
            self._button(press)
            self.buttons.add(name)
        elif not on and name in self.buttons:
            self.buttons.discard(name)
            self._button(let_go)

    def leave(self, name):
        """Make the game see that a button is up: it looks at both itself when the cursor leaves and enters its window.

        Without room around the window, the button is pressed and let go once more.
        """
        area = self.area()
        if not area:
            raise GameError("The game window is not in front any more.")
        x, y, width, height = area
        left, top, wide, high = (self._u.GetSystemMetrics(i) for i in (76, 77, 78, 79))     # all screens together
        middle = x + width // 2, y + height // 2
        spots = ((middle[0], y - 12), (x - 12, middle[1]), (x + width + 12, middle[1]), (middle[0], y + height + 12))
        spot = next(((a, b) for a, b in spots if left <= a < left + wide and top <= b < top + high), None)
        if spot:
            self._u.SetCursorPos(*spot)
            time.sleep(0.1)
        else:
            _, press, let_go = BUTTONS[name]
            self._button(press)
            time.sleep(0.05)
            self._button(let_go)
        self.cursor(0, 0)

    def _button(self, flag, data=0):
        letting_go = flag in (0x0004, 0x0010)
        if not letting_go and not self.in_front():
            raise GameError("The game window is not in front any more.")
        event = self._Input(0, self._Either(mouse=self._Mouse(0, 0, data & 0xFFFFFFFF, flag, 0, 0)))
        if self._u.SendInput(1, ctypes.byref(event), ctypes.sizeof(event)) != 1 and not letting_go:
            raise GameError(f"Windows refused the click (error {ctypes.get_last_error()}).")

    def cursor_moved(self):
        """True if the cursor is no longer where this app put it."""
        p = self._w.POINT()
        self._u.GetCursorPos(ctypes.byref(p))
        return bool(self.placed) and max(abs(p.x - self.placed[0]), abs(p.y - self.placed[1])) > 3

    def hold(self, key, on):
        """Keep a key (scan code) down, or let go of it.

        Pressed again each time, like a held key repeats, so the player touching the same key does not end it.
        """
        if on or key in self.down:
            self._send(key, on)

    def tap(self, key):
        self._send(key, True)
        time.sleep(0.1)
        self._send(key, False)

    def release(self):
        for name in list(self.buttons):
            self.button(name, False)
        for key in list(self.down):
            self._send(key, False)

    def _send(self, key, press):
        if press and not self.in_front():
            raise GameError("The game window is not in front any more.")
        event = self._Input(1, self._Either(key=self._Key(0, key, 0x8 | (0 if press else 0x2), 0, 0)))
        sent = self._u.SendInput(1, ctypes.byref(event), ctypes.sizeof(event))
        (self.down.add if press else self.down.discard)(key)
        if sent != 1 and press:
            raise GameError(f"Windows refused the key press (error {ctypes.get_last_error()}).")

    def beep(self):
        self._u.MessageBeep(0x40)


def put_over(window, area, spot):
    """Move a window of this app above the game. window: its handle. spot(area, size) -> left, top."""
    from ctypes import wintypes as w
    u, r = ctypes.WinDLL("user32"), w.RECT()
    u.GetWindowRect.argtypes = [w.HWND, ctypes.POINTER(w.RECT)]
    u.SetWindowPos.argtypes = [w.HWND, w.HWND, *[ctypes.c_int] * 4, w.UINT]
    if u.GetWindowRect(window, ctypes.byref(r)):
        x, y = spot(area, (r.right - r.left, r.bottom - r.top))
        u.SetWindowPos(window, -1, x, y, 0, 0, 0x0001 | 0x0010)     # above all, same size, does not take the focus


class Watcher:
    """Notes the player's clicks and a few keys while the game is in front. Only used while recording a city trip.

    It has its own thread, because the two clicks of a double click are close together.
    """

    def __init__(self, pad, now=time.monotonic):
        self._pad, self._now, self._found, self._end = pad, now, queue.Queue(), threading.Event()
        threading.Thread(target=self._run, name="watcher", daemon=True).start()

    def close(self):
        self._end.set()

    def take(self):
        """[(time, name, x, y)] since the last call. x, y: shares of the game window."""
        out = []
        while not self._found.empty():
            out.append(self._found.get())
        return out

    def _run(self):
        u, w = self._pad._u, self._pad._w
        state = ctypes.WinDLL("user32").GetAsyncKeyState
        state.restype = ctypes.c_short
        u.ScreenToClient.argtypes = [w.HWND, ctypes.POINTER(w.POINT)]
        was = {}
        while not self._end.wait(0.008):
            hwnd = self._pad.in_front()
            for name, code in WATCHED.items():
                value = state(code)
                down = bool(value & 0x8000)
                if hwnd and (down or value & 1) and not was.get(name, True):
                    p, r = w.POINT(), w.RECT()
                    u.GetCursorPos(ctypes.byref(p))
                    u.ScreenToClient(hwnd, ctypes.byref(p))
                    u.GetClientRect(hwnd, ctypes.byref(r))
                    x, y = p.x / max(1, r.right), p.y / max(1, r.bottom)
                    if 0 <= x <= 1 and 0 <= y <= 1:
                        self._found.put((self._now(), name, x, y))
                was[name] = down


class Hotkeys:
    """Keys that work while the game is in front. The game sees them too."""

    def __init__(self):
        self._u = ctypes.WinDLL("user32")
        self._u.GetAsyncKeyState.restype = ctypes.c_short
        self._was = {name: True for name in HOTKEYS}        # a key already held down does not count
        self.pressed()

    def pressed(self):
        """Names of the hotkeys pressed since the last call."""
        out = set()
        for name, code in HOTKEYS.items():
            value = self._u.GetAsyncKeyState(code)
            down = bool(value & 0x8000)
            if (down or value & 1) and not self._was[name]:
                out.add(name.split()[0])
            self._was[name] = down
        return out
