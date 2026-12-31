"""Holds another camera view: field of view, distance and angle. The only part of the app that changes the game's memory.

It changes how the picture is drawn and nothing else: eight numbers of the camera object, listed in OWN. The game's own
values for them stay where they are, so the normal view can always be worked out again.
It has its own thread and its own access to the game, so that trouble here does not reach a flight.
"""
from __future__ import annotations

import ctypes
import math
import struct
import threading
import time
from typing import NamedTuple, Optional

from acetrainer.game import CAMERA_NAME, CAMERA_SLOT, GameError, Memory, _pointer, find_objects, is_a, slot

# Places in the camera object. The first group was confirmed on the live client on 2026-12-28.
FOV = 208                               # game's own: field of view (radians), aspect, near, far
SCALES = 224                            # projection matrix, 4x4
SCALE_X, SCALE_Y, DEPTH, SHIFT = SCALES, SCALES + 20, SCALES + 40, SCALES + 56      # SHIFT is two numbers
# The camera that follows the ship: from CCamera in the 4.6 source, not confirmed live, so read_rig checks it.
OWN_DISTANCE, OWN_HEIGHT, FIRST_PERSON = 384, 388, 409
DISTANCE, HEIGHT, OLD_HEIGHT, OLD_DISTANCE, ORBIT, LOOK_AHEAD, SPEED = 460, 464, 488, 492, 500, 504, 508
SIZE = 512
OWN = {SCALE_X, SCALE_Y, DEPTH, SHIFT, SHIFT + 4, DISTANCE, HEIGHT, LOOK_AHEAD}     # all that is ever written

FOVS, DISTANCES, ANGLES = (1, 1000), (60, 10_000_000), (-88, 88)     # upside down from 180 to 360 degrees
NEAREST = DISTANCES[0]                  # where the game keeps its own camera
BEHIND = 1000                           # metres behind the real camera in which things are still drawn
RIG = 300                               # the game shortens this to 60 in flight; large = steadier angle
SLOW, FAST = 0.1, 0.004                 # seconds between looks; the angle must beat every picture the game draws
SEARCH_AGAIN = 10.0
CHANGED, SEARCHING = "The view is changed.", "Looking for the camera..."      # Zoom.status when all is well
FOUGHT = 3.0                            # seconds of being undone after which it gives up


class Look(NamedTuple):
    """What to hold. None: leave that to the game."""
    fov: Optional[float] = None         # degrees, top to bottom
    distance: Optional[float] = None    # metres from the ship
    angle: Optional[float] = None       # degrees above the ship; 88 is straight down


NORMAL = Look()


def close(a, b):
    return abs(a - b) <= 1e-3 * max(1, abs(b))


def scales(fov, aspect):
    """(_11, _22) of the projection matrix. fov in radians."""
    y = 1 / math.tan(fov / 2)
    return y / aspect, y


def slide(near, far, back):
    """(_33, _43, _44) for a view slid back this far. back = 0 gives the game's own values.

    The depth range moves along: the game's far plane would otherwise cut off everything.
    """
    n, f = max(near, back - BEHIND), far + back
    depth = f / (f - n)
    return depth, (back - n) * depth, back


def read_lens(blob):
    """(fov, aspect, near, far) of the game itself if blob is a camera with a usable projection, else None."""
    lens, m = struct.unpack_from("<4f", blob, FOV), struct.unpack_from("<16f", blob, SCALES)
    fov, aspect, near, far = lens
    if not all(map(math.isfinite, lens + m)):
        return None
    if not (0.2 < fov < 3.0 and 0.5 < aspect < 5 and 0 < near < far):
        return None
    if any(m[i] for i in (1, 2, 3, 4, 6, 7, 8, 9, 12, 13)) or not (0 <= m[15] <= DISTANCES[1] and close(m[11], 1)):
        return None
    depth, shift, _ = slide(near, far, m[15])           # also right while this app holds a distance
    return lens if close(m[10], depth) and close(m[14], shift) else None


def read_rig(blob):
    """True if the part that follows the ship is laid out as expected."""
    def f(at):
        return struct.unpack_from("<f", blob, at)[0]

    values = [f(at) for at in (OWN_DISTANCE, OWN_HEIGHT, DISTANCE, HEIGHT, OLD_DISTANCE, OLD_HEIGHT, LOOK_AHEAD, SPEED)]
    if not all(map(math.isfinite, values)):
        return False
    own_distance, own_height, distance, height, old_distance, old_height, ahead, speed = values
    return (close(old_distance, distance) and close(old_height, height) and 1 < own_distance < 2000
            and abs(own_height) < 2000 and blob[FIRST_PERSON] in (0, 1)
            and struct.unpack_from("<i", blob, ORBIT)[0] in (0, 1) and 0 <= ahead <= 1 and 0 <= speed <= 10)


class Writer:
    """Write access to the game. Windows only."""

    def __init__(self, pid):
        from ctypes import wintypes as w
        self._k = k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.OpenProcess.restype = w.HANDLE
        k.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
        k.CloseHandle.argtypes = [w.HANDLE]
        k.WriteProcessMemory.argtypes = [w.HANDLE, ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t,
                                         ctypes.POINTER(ctypes.c_size_t)]
        self._handle = k.OpenProcess(0x0020 | 0x0008, False, pid)       # VM_WRITE | VM_OPERATION
        if not self._handle:
            raise GameError(f"Windows did not allow it (error {ctypes.get_last_error()}).")

    def write(self, address, data):
        done = ctypes.c_size_t(0)
        if not self._k.WriteProcessMemory(self._handle, address, data, len(data), ctypes.byref(done)):
            raise GameError(f"Windows did not allow it (error {ctypes.get_last_error()}).")

    def close(self):
        if self._handle:
            self._k.CloseHandle(self._handle)
            self._handle = None


class Refused(GameError):
    """Not tried again until the player asks for something else."""


class Zoom:
    """open(), then hold() as often as wanted, from any thread. close() brings the normal view back."""

    def __init__(self, pid, make_memory=Memory, make_writer=Writer, now=time.monotonic):
        self.pid, self.status = pid, ""         # status: for the player, "" when there is nothing to say
        self._make_memory, self._make_writer, self._now = make_memory, make_writer, now
        self._mem = self._writer = self._camera = self._vtable = self._rig_at = None
        self._want = NORMAL, False
        self._held = set()                      # what is not the game's own now: "fov", "distance", "angle"
        self._reset = False
        self._refused = None                    # the Look that did not work
        self._search_at, self._written, self._undone = 0.0, {}, None
        self._end, self._thread = threading.Event(), None

    def open(self):
        self._thread = threading.Thread(target=self._run, name="zoom", daemon=True)
        self._thread.start()
        return self

    def hold(self, look, flying):
        """flying: False in a city, or when it is not known. The angle is then not touched at all, not even put back,
        because the same numbers belong to the camera behind the character there."""
        self._want = look, flying

    def reset(self):
        """Bring the normal view back even if this app did not change it, for example after it was killed."""
        self._refused, self._reset = None, True

    def close(self, wait=0.0):
        self._end.set()
        if self._thread and wait:
            self._thread.join(wait)

    def _run(self):
        try:
            while not self._end.is_set():
                self.step()
                time.sleep(FAST if "angle" in self._held else SLOW)     # sleep, as Event.wait is too coarse on Windows
        finally:
            self.finish()

    def finish(self):
        try:
            for _ in range(20):                 # the game may be changing it just now
                if not (self._held and self._camera):
                    break
                self._apply(NORMAL, self._want[1])
                time.sleep(0.002)
        except Exception:                       # the game is closed: nothing to bring back
            pass
        for one in (self._mem, self._writer):
            if one:
                one.close()

    def step(self):
        look, flying = self._want
        if self._reset:
            self._reset, self._held, self._written = False, {"fov", "distance", "angle"}, {}
        if self._refused is not None:
            if look == self._refused:
                return
            self._refused = None
        if look == NORMAL and not self._held:
            self.status = ""
            return
        try:
            if self._ready():
                self.status = self._apply(look, flying)
        except Refused as e:
            self._give_up(look, str(e))
        except GameError as e:
            self._camera, self.status, self._search_at = None, str(e), self._now() + SEARCH_AGAIN
        except Exception as e:
            self._give_up(look, f"Stopped by an error: {e}")

    def _give_up(self, look, why):
        self._refused, self.status = look, f"{why} The view is left to the game."
        self._held = set()

    # finding the camera
    def _ready(self):
        """True if there is a camera to change. Whatever is there is checked again before every change."""
        if self._camera is None:
            if self._now() < self._search_at:
                return False
            self.status = SEARCHING
            if self._mem is None:
                self._mem = self._make_memory(self.pid)
            self._camera = self._find()
            self._vtable = self._mem.read(self._camera, 8)
        return True

    def _find(self):
        mem = self._mem
        base, size = mem.module()
        known = _pointer(mem, slot(mem, CAMERA_SLOT, CAMERA_NAME))
        if is_a(mem, base, size, known, CAMERA_NAME):
            return known
        for cameras in find_objects(mem, CAMERA_NAME, CAMERA_SLOT):
            usable = [c for c in cameras if read_lens(mem.read(c, SIZE))]
            if len(usable) == 1:
                return usable[0]
        raise GameError("The game's camera was not found.")

    # changing it
    def _apply(self, look, flying):
        """Make the camera like look, and what is not in it like the game's own. Returns what to tell the player."""
        blob = self._mem.read(self._camera, SIZE)
        if blob[:8] != self._vtable:            # replaced; the same place in the game's list has the new one
            self._camera, self._rig_at, self._written = None, None, {}
            return SEARCHING
        lens = read_lens(blob)
        if lens is None:                        # just being changed by the game
            return self.status
        fov, aspect, near, far = lens
        wanted = {}
        if look.fov is not None or "fov" in self._held:
            turn = fov if look.fov is None else math.radians(look.fov + (0.5 if look.fov % 360 == 0 else 0))
            wanted.update(zip((SCALE_X, SCALE_Y), scales(turn, aspect)))
        if look.distance is not None or "distance" in self._held:
            wanted.update(zip((DEPTH, SHIFT, SHIFT + 4), slide(near, far, (look.distance or NEAREST) - NEAREST)))
        self._check_undone(blob, wanted)
        for at, value in wanted.items():
            self._set(blob, at, value)
        self._written = wanted
        said = self._tilt(blob, look.angle, flying)
        self._held = ({name for name, value in zip(("fov", "distance"), look) if value is not None}
                      | self._held & {"angle"})
        return said or ("" if look == NORMAL else CHANGED)

    def _check_undone(self, blob, wanted):
        """Give up if the game keeps putting its own values back, instead of fighting it."""
        undone = any(not close(struct.unpack_from("<f", blob, at)[0], value) for at, value in self._written.items())
        if not undone:
            self._undone = None
        elif self._undone is None:
            self._undone = self._now()
        elif self._now() - self._undone > FOUGHT:
            self._undone, self._written = None, {}
            raise Refused("The game keeps undoing the change.")

    def _tilt(self, blob, angle, flying):
        if not flying:
            self._held.discard("angle")         # the game brings its own angle back by itself
            return "" if angle is None else "The angle waits until you fly."
        if angle is None:
            if "angle" in self._held:
                self._held.discard("angle")
                if self._rig_known(blob):
                    for at, value in zip((DISTANCE, HEIGHT), struct.unpack_from("<2f", blob, OWN_DISTANCE)):
                        self._set(blob, at, value)
                    self._set(blob, LOOK_AHEAD, 1.0)
            return ""
        if "angle" not in self._held and not self._rig_known(blob):
            return "The angle cannot be changed on this client."
        if blob[FIRST_PERSON]:
            self._held.discard("angle")
            return "The angle needs the game's third-person view."
        self._held.add("angle")
        a = math.radians(angle)
        for at, value in ((DISTANCE, RIG * math.cos(a)), (HEIGHT, RIG * math.sin(a)), (LOOK_AHEAD, 0.0)):
            self._set(blob, at, value)
        return ""

    def _rig_known(self, blob):
        """Checked once for each camera: while the angle is held, the game's copies are always a step behind."""
        if self._rig_at == self._camera:
            return True
        for _ in range(20):                     # a look can land in the middle of a change by the game
            if read_rig(blob):
                self._rig_at = self._camera
                return True
            time.sleep(0.002)
            blob = self._mem.read(self._camera, SIZE)
        return False

    def _set(self, blob, at, value):
        """Write one number, if it is not there already."""
        if at not in OWN:
            raise ValueError(f"+{at} is not a number of the view")
        data = struct.pack("<f", value)
        if blob[at:at + 4] != data:
            if self._writer is None:
                try:
                    self._writer = self._make_writer(self.pid)
                except GameError as e:
                    raise Refused(str(e))
            try:
                self._writer.write(self._camera + at, data)
            except GameError as e:
                raise Refused(str(e))
