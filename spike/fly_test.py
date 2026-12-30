"""THROWAWAY SPIKE: can an app read HP and position live, and does the game accept mouse and keys from it?

Never writes to the game's memory. Needs probe.py in the same folder.

    python fly_test.py --id 12345              1. only read, for 30 seconds
    python fly_test.py --id 12345 --steer      2. turn the ship and brake for about 15 seconds
    python fly_test.py --id 12345 --buttons    3. boost with space, then fire with left and right click
    python fly_test.py --id 12345 --respawn    4. wait until the gear dies, then press Esc

12345 is your character ID.
Keys and mouse are used only while the game window is in front. F10 stops at any time.
Each run saves its result to fly_report.json.
"""
import argparse
import json
import math
import struct
import sys
import time
from array import array

import probe
from probe import ProbeError

KEY_ESC, KEY_S, KEY_SPACE = 0x01, 0x1F, 0x39         # keyboard scan codes
TICK = 0.05
SIDE = 0.3                          # how far from the centre, as a share of the way to the edge
MIN_RATE = 5.0                      # degrees per second that count as "the ship is turning"


SHIP_SLOT = 0x1026A40               # where the exe keeps its pointer to the ship; may move in a game update
POS, UP, DIR = 48, 72, 84             # in the ship object; proven live on 2026-12-29
STATE = 216                         # 0 = normal flight; from the ao-4.6 order, to be checked
DUMP = 0x180                        # bytes of the ship object shown when something is not found


class NotFound(ProbeError):
    """Carries what was seen, so the next version can be fixed without guessing."""

    def __init__(self, message, clues):
        super().__init__(message)
        self.clues = clues


def id_places(blob, ident):
    """The bytes that follow each place the ID appears (from 96 on, which skips the guild name)."""
    return [{"id_at": i, "bytes_96_to_288": blob[i + 96:i + 288].hex()}
            for i in list(probe.find_all(blob, struct.pack("<I", ident)))[:4]]


def is_ship(mem, base, size, address):
    """True if the object at address says its own class name is CShuttleChild."""
    def inside(p, room):
        return base <= p <= base + size - room

    if not 0x10000 <= address < 0x7FFFFFFF0000 or address % 8:
        return False
    vtable = struct.unpack("<Q", mem.read(address, 8))[0]
    if not inside(vtable - 8, 8):
        return False
    locator = struct.unpack("<Q", mem.read(vtable - 8, 8))[0]
    if not inside(locator, 24):
        return False
    info = struct.unpack("<6I", mem.read(locator, 24))
    return ((info[0], info[1], info[5]) == (1, 0, locator - base) and inside(base + info[3], 64)
            and mem.read(base + info[3] + 16, 20) == b".?AVCShuttleChild@@\0")


def find_ships(mem):
    """Yields lists of ship addresses, from the quickest way of looking to the slowest."""
    base, size = mem.module()
    known = struct.unpack("<Q", mem.read(base + SHIP_SLOT, 8))[0]
    if is_ship(mem, base, size, known):
        yield [known]
    print("Quick way did not work, checking the exe's own pointers...")
    image = b"".join(mem.read(base + o, min(probe.CHUNK, size - o)) for o in range(0, size, probe.CHUNK))
    vtables = probe.find_vtables(image, base, "CShuttleChild")
    if not vtables:
        raise ProbeError("Ship class name not found in the client.")
    starts = {struct.pack("<Q", v) for v in vtables}
    pointers = {p for p in array("Q", image[:len(image) // 8 * 8])
                if 0x10000 <= p < 0x7FFFFFFF0000 and not p & 7 and not base <= p < base + size}
    yield [p for p in pointers if mem.read(p, 8) in starts]
    print("Still nothing, searching all of the game's memory (slow)...")
    yield probe.find_objects(mem, {"ship": vtables})["ship"]


class Ship:
    """The player's own ship, read directly once its address and field positions are known."""

    def __init__(self, mem, ident, sleep=time.sleep):
        self.mem, self.sleep = mem, sleep
        self.id = ident
        self.locate()

    def locate(self):
        """Find the ship and its character data. Shows what is there if it cannot."""
        seen = []
        for ships in find_ships(self.mem):
            for address in ships:
                blob = self.mem.read(address, probe.OBJECT_BYTES)
                at, _ = probe.read_character(blob, self.id)
                if at is not None:
                    self.address, self.id_at, self.vtable = address, at, blob[:8]
                    self.check_pose()
                    return
            seen += ships
        clues = {"ships": len(set(seen))}
        if seen:
            clues["ship_start"] = self.mem.read(seen[0], DUMP).hex()
            clues["id_seen_at"] = id_places(self.mem.read(seen[0], 0x10000), self.id)
        raise NotFound(f"No ship data for character ID {self.id}.", clues)

    def check_pose(self):
        """Stop if the known places do not hold a position and a direction (game updated?)."""
        for _ in range(20):
            head = self.mem.read(self.address, DUMP)
            pos = probe.vec3(head, POS)
            if pos and 1 <= max(map(abs, pos)) <= 1e5 and probe.is_unit(probe.vec3(head, DIR)):
                return
            self.sleep(0.1)
        raise NotFound("Position is not where it was before. Did the game update?", {"ship_start": head.hex()})

    def read(self):
        """Current state, or None if the ship object is gone (map change)."""
        if self.mem.read(self.address, 8) != self.vtable:
            return None
        pose = self.mem.read(self.address, DUMP)
        info = self.mem.read(self.address + self.id_at, probe.CHARACTER_BYTES)
        if probe.u32(info, 0) != self.id:
            return None
        return {"pos": probe.vec3(pose, POS), "dir": probe.vec3(pose, DIR), "up": probe.vec3(pose, UP),
                "state": probe.u32(pose, STATE), **probe.character_fields(info)}

    def read_or_find(self):
        state = self.read()
        if state is None:
            self.locate()
            state = self.read()
        return state


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def turn_step(a, b):
    """(sideways, upward) degrees turned between two samples, as seen from the ship.

    Unlike compass angles this stays right when the ship is steep or flies over the top.
    """
    d, u = a["dir"], a["up"]
    side = (u[1] * d[2] - u[2] * d[1], u[2] * d[0] - u[0] * d[2], u[0] * d[1] - u[1] * d[0])
    ahead = dot(b["dir"], d)
    return math.degrees(math.atan2(dot(b["dir"], side), ahead)), math.degrees(math.atan2(dot(b["dir"], u), ahead))


def turning(samples):
    """Total angles, and the rates in the last part of the turn.

    The game builds a turn up slowly and keeps what is left of the previous one, so an opposite
    turn first has to cancel that. Only the end shows what the cursor position does.
    """
    steps = [turn_step(a, b) for a, b in zip(samples, samples[1:])]
    n = max(1, len(steps) // 4)
    seconds = samples[-1]["t"] - samples[-1 - n]["t"]
    return {"side": round(sum(s for s, _ in steps), 1), "up": round(sum(u for _, u in steps), 1),
            "side_rate_at_end": round(sum(s for s, _ in steps[-n:]) / seconds, 1),
            "up_rate_at_end": round(sum(u for _, u in steps[-n:]) / seconds, 1)}


def speed(samples):
    seconds = samples[-1]["t"] - samples[0]["t"]
    way = sum(math.dist(a["pos"], b["pos"]) for a, b in zip(samples, samples[1:]))
    return way / seconds if seconds > 0 else 0.0


def hold(ship, pad, seconds):
    """Read the ship for a while. Stops the test if the player or the game needs it to."""
    samples, end = [], pad.now() + seconds
    while pad.now() < end:
        pad.check()
        s = ship.read()
        if s is None or not s["pos"]:
            raise ProbeError("Lost the ship during the test (map change?).")
        if s["hp"] <= 0:
            raise ProbeError("The gear died during the test. Try again somewhere without enemies.")
        if pad.cursor_moved():
            where = [round(v) for v in s["pos"]]
            raise ProbeError(f"Something else moved the mouse at position {where}. The game does this at the "
                             "map edge. Fly to the middle of the map and try again, hands off the mouse.")
        samples.append({**s, "t": pad.now()})
        pad.sleep(TICK)
    return samples


def steer_test(ship, pad):
    result, trace = {}, []

    def fly(name, seconds):
        samples = hold(ship, pad, seconds)
        trace.extend([name, round(s["t"], 3), *(round(v, 3) for v in (*s["pos"], *s["dir"], *s["up"]))]
                     for s in samples)
        return samples

    try:
        pad.cursor(0, 0)
        fly("centre", 1.0)
        straight = fly("straight", 1.0)
        result["straight"] = {**turning(straight), "speed": round(speed(straight))}
        if result["straight"]["speed"] < 5:     # a stopped ship ignores the mouse
            raise ProbeError("The ship is not moving. Press W to fly, then run this again.")
        # Each way back takes longer, because it first cancels the turn before it.
        for name, x, y, seconds in (("right", SIDE, 0, 1.0), ("left", -SIDE, 0, 2.0), ("right_again", SIDE, 0, 0.7),
                                    ("up", 0, -SIDE, 1.0), ("down", 0, SIDE, 2.0), ("up_again", 0, -SIDE, 0.7)):
            pad.cursor(x, y)
            result[name] = turning(fly(name, seconds))
        pad.cursor(0, 0)
        result["centre_after"] = turning(fly("centre", 1.0))
        before = speed(fly("before brake", 1.0))
        pad.key(KEY_S, True)
        fly("brake", 1.0)
        result["brake"] = {"speed_before": round(before), "speed_holding_s": round(speed(fly("brake", 1.0)))}
    finally:
        pad.release()

    def both_ways(a, b, key):
        a, b = result[a][key], result[b][key]
        return abs(a) >= MIN_RATE and abs(b) >= MIN_RATE and a * b < 0

    brake = result["brake"]
    result["mouse_left_right_works"] = both_ways("right", "left", "side_rate_at_end")
    result["mouse_up_down_works"] = both_ways("up", "down", "up_rate_at_end")
    result["keys_work"] = brake["speed_holding_s"] < brake["speed_before"] * 0.8
    result["trace"] = trace         # goes to the file only
    return result


def pressed_flags(before, during, after):
    """Offsets of whole numbers that are 0, then 1 while the button is held, then 0 again."""
    zero, one = bytes(4), b"\1\0\0\0"
    return {o for o in range(0, len(before[0]) - 3, 4)
            if all(b[o:o + 4] == zero for b in before + after) and all(b[o:o + 4] == one for b in during)}


def buttons_test(ship, pad):
    def snapshots(count=4):
        out = []
        for _ in range(count):
            hold(ship, pad, 0.1)
            out.append(ship.mem.read(ship.address, probe.OBJECT_BYTES))
        return out

    result, flags = {}, {}
    try:
        pad.cursor(0, 0)
        hold(ship, pad, 1.0)
        before = speed(hold(ship, pad, 1.0))
        if before < 5:
            raise ProbeError("The ship is not moving. Press W to fly, then run this again.")
        pad.key(KEY_SPACE, True)
        hold(ship, pad, 0.7)
        boosted = speed(hold(ship, pad, 0.8))
        pad.key(KEY_SPACE, False)
        result["space"] = {"speed_before": round(before), "speed_holding_space": round(boosted)}
        hold(ship, pad, 1.5)
        for name in ("left", "right"):
            idle = snapshots()
            pad.button(name, True)
            hold(ship, pad, 0.2)
            during = snapshots()
            pad.button(name, False)
            hold(ship, pad, 0.5)
            flags[name] = pressed_flags(idle, during, snapshots())
    finally:
        pad.release()
    # The ao-4.6 ship keeps "right button down" and "left button down" next to each other.
    pairs = sorted(o for o in flags["right"] if o + 4 in flags["left"])
    result["space_works"] = boosted > before * 1.2
    result["clicks_work"] = True if pairs else None         # None: only your eyes can tell
    result["click_flags"] = {"right_then_left_at": pairs, **{k: sorted(v)[:20] for k, v in flags.items()}}
    return result


def respawn_test(ship, pad, first_wait=8.0, tries=4):
    print("Waiting for the gear to die. Play normally; F10 stops.")
    while True:
        pad.check(need_front=False)
        dead = ship.read_or_find()
        if dead["hp"] <= 0:
            break
        pad.sleep(0.2)
    print(f"Dead at {dead['pos']}. Hands off: pressing Esc in {first_wait:.0f} seconds.")
    died = pad.now()
    pad.sleep(first_wait)
    presses, states = 0, [dead["state"]]
    try:
        while presses < tries:
            state = ship.read_or_find()
            if state["hp"] > 0:             # alive again, so Esc would open a menu instead
                break
            pad.check()
            presses += 1
            pad.key(KEY_ESC, True)
            pad.sleep(0.1)
            pad.key(KEY_ESC, False)
            wait = pad.now() + 5
            while pad.now() < wait and (state := ship.read_or_find())["hp"] <= 0:
                if state["state"] != states[-1]:
                    states.append(state["state"])
                pad.check(need_front=False)
                pad.sleep(0.2)
    finally:
        pad.release()
    pad.sleep(2)
    state = ship.read_or_find()
    states.append(state["state"])
    alive = state["hp"] > 0
    return {"alive_again": alive, "esc_presses": presses, "seconds": round(pad.now() - died, 1),
            "died_at": dead["pos"], "died_on_map": dead["map"], "states": states, "now_at": state["pos"], "now_on_map": state["map"],
            "distance_to_fly_back": round(math.dist(dead["pos"], state["pos"]), 1) if alive and dead["map"] == state["map"] else None}


class WindowsPad:
    """Mouse and keys through normal Windows input, only while the game window is in front."""

    def __init__(self, pid):
        import ctypes
        from ctypes import wintypes as w
        self.ct, self.w, self.pid, self.down, self.placed = ctypes, w, pid, set(), None
        self.u = u = ctypes.WinDLL("user32", use_last_error=True)
        u.SetProcessDPIAware()
        u.GetForegroundWindow.restype = w.HWND
        u.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
        u.GetClientRect.argtypes = [w.HWND, ctypes.POINTER(w.RECT)]
        u.ClientToScreen.argtypes = [w.HWND, ctypes.POINTER(w.POINT)]
        u.GetAsyncKeyState.restype = ctypes.c_short

        class Mouse(ctypes.Structure):      # only here to give the union its real size
            _fields_ = [("dx", w.LONG), ("dy", w.LONG), ("data", w.DWORD), ("flags", w.DWORD),
                        ("time", w.DWORD), ("extra", ctypes.c_size_t)]

        class Key(ctypes.Structure):
            _fields_ = [("vk", w.WORD), ("scan", w.WORD), ("flags", w.DWORD),
                        ("time", w.DWORD), ("extra", ctypes.c_size_t)]

        class Either(ctypes.Union):
            _fields_ = [("mouse", Mouse), ("key", Key)]

        class Input(ctypes.Structure):
            _fields_ = [("type", w.DWORD), ("u", Either)]

        self.Mouse, self.Key, self.Either, self.Input = Mouse, Key, Either, Input
        u.GetCursorPos.argtypes = [ctypes.POINTER(w.POINT)]
        u.SendInput.argtypes = [w.UINT, ctypes.POINTER(Input), ctypes.c_int]

    now = staticmethod(time.monotonic)
    sleep = staticmethod(time.sleep)

    def in_front(self):
        hwnd, pid = self.u.GetForegroundWindow(), self.w.DWORD()
        self.u.GetWindowThreadProcessId(hwnd, self.ct.byref(pid))
        return hwnd if pid.value == self.pid else None

    def check(self, need_front=True):
        if self.u.GetAsyncKeyState(0x79) & 0x8000:      # F10
            raise ProbeError("F10 pressed.")
        if need_front and not self.in_front():
            raise ProbeError("The game window is not in front any more.")

    def cursor(self, x, y):
        """Place the cursor in the game window: 0,0 is the centre, 1,1 the bottom right corner."""
        hwnd = self.in_front()
        if not hwnd:
            raise ProbeError("The game window is not in front any more.")
        r, p = self.w.RECT(), self.w.POINT()
        self.u.GetClientRect(hwnd, self.ct.byref(r))
        p.x, p.y = int(r.right / 2 * (1 + x)), int(r.bottom / 2 * (1 + y))
        self.u.ClientToScreen(hwnd, self.ct.byref(p))
        self.u.SetCursorPos(p.x, p.y)
        self.placed = (p.x, p.y)

    def cursor_moved(self):
        """True if the cursor is no longer where this test put it."""
        p = self.w.POINT()
        self.u.GetCursorPos(self.ct.byref(p))
        return bool(self.placed) and max(abs(p.x - self.placed[0]), abs(p.y - self.placed[1])) > 3

    def key(self, scan, press):
        self._send(scan, press, 1, self.Either(key=self.Key(0, scan, 0x8 | (0 if press else 0x2), 0, 0)))

    def button(self, name, press):
        flag = {"left": (0x2, 0x4), "right": (0x8, 0x10)}[name][0 if press else 1]
        self._send(name, press, 0, self.Either(mouse=self.Mouse(0, 0, 0, flag, 0, 0)))

    def _send(self, what, press, kind, content):
        if press and not self.in_front():
            raise ProbeError("The game window is not in front any more.")
        event = self.Input(kind, content)
        if self.u.SendInput(1, self.ct.byref(event), self.ct.sizeof(event)) != 1:
            raise ProbeError(f"Windows refused the input (error {self.ct.get_last_error()}).")
        (self.down.add if press else self.down.discard)(what)

    def release(self):
        for what in list(self.down):
            (self.button if isinstance(what, str) else self.key)(what, False)


def wait_for_front(pad, seconds=30):
    print("Click into the game now, fly forward (press W if the ship is stopped) in open air away from walls and enemies, then hands off.")
    end = pad.now() + seconds
    while not pad.in_front():
        pad.check(need_front=False)
        if pad.now() > end:
            raise ProbeError("The game window never came to the front.")
        pad.sleep(0.2)
    print("Starting in 3 seconds. F10 stops.")
    pad.sleep(3)


def watch(ship, pad, seconds=30):
    print("Only reading. Fly around and compare HP and position with the game. F10 stops.")
    samples, end = [], pad.now() + seconds
    while pad.now() < end:
        pad.check(need_front=False)
        s = ship.read_or_find()
        samples.append(s)
        print(f"HP {s['hp']:.0f}/{s['hp_max']}  shield {s['shield']:.0f}/{s['shield_max']}  "
              f"SP {s['sp']}/{s['sp_max']}  fuel {s['fuel']:.0f}/{s['fuel_max']}  state {s['state']}  map {s['map']}  "
              f"position {[round(v) for v in s['pos']]}  direction {[round(v, 2) for v in s['dir']]}")
        pad.sleep(0.5)
    # 1.0 means the direction field really points the way the ship flies.
    agree = [sum((b - a) * d for a, b, d in zip(s["pos"], e["pos"], s["dir"])) / math.dist(s["pos"], e["pos"])
             for s, e in zip(samples, samples[1:]) if math.dist(s["pos"], e["pos"]) > 5]
    return {"direction_matches_movement": round(sum(agree) / len(agree), 2) if agree else None,
            "moved": round(sum(math.dist(a["pos"], b["pos"]) for a, b in zip(samples, samples[1:])), 1),
            "first": samples[0], "last": samples[-1]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--id", type=int, required=True, help="character ID")
    ap.add_argument("--process", default="SkyClient.exe")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--steer", action="store_true")
    mode.add_argument("--buttons", action="store_true")
    mode.add_argument("--respawn", action="store_true")
    args = ap.parse_args()
    if sys.platform != "win32":
        raise ProbeError("Run this on the Windows PC where the game is running.")

    test = "steer" if args.steer else "buttons" if args.buttons else "respawn" if args.respawn else "read"
    report = {"test": test}
    try:
        mem = probe.open_windows(args.process)
        print("Looking for your ship...")
        started = time.monotonic()
        ship, pad = Ship(mem, args.id), WindowsPad(mem.pid)
        print(f"Found it in {time.monotonic() - started:.2f} seconds.")
        if test == "steer":
            wait_for_front(pad)
            report["result"] = steer_test(ship, pad)
        elif test == "buttons":
            print("This fires both weapons straight ahead. Make sure no player is in front of you.")
            wait_for_front(pad)
            report["result"] = buttons_test(ship, pad)
        elif test == "respawn":
            report["result"] = respawn_test(ship, pad)
        else:
            report["result"] = watch(ship, pad)
    except ProbeError as e:
        report["stopped"] = str(e)
        report.update(getattr(e, "clues", {}))
        raise
    finally:
        with open("fly_report.json", "w") as f:
            json.dump(report, f)
        if "trace" in report.get("result", {}):
            del report["result"]["trace"]
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    try:
        main()
    except ProbeError as e:
        sys.exit(f"STOPPED: {e}")
    except KeyboardInterrupt:
        pass
