"""Finds the player's ship in the running game and reads it. Read-only: the game is opened without write rights.

The exe keeps a pointer to the ship and to the other things that are read. If a game update moves these pointers, they
are found by the C++ class name (RTTI): name -> type descriptor -> object locator -> vtable -> object.
Field places were measured on the live 64-bit client on 2026-12-29, and still fit the client of 2026-12-30.
"""
from __future__ import annotations

import ctypes
import math
import struct
import subprocess
import sys
import time
from array import array

from acetrainer.state import NATIONS, State
from acetrainer.view import View

PROCESS = "SkyClient.exe"
CLASS_NAME = b".?AVCShuttleChild@@\0"
ANTI_CHEAT = ("EasyAntiCheat", "EasyAntiCheat_EOS", "BEService", "xhunter1", "vgc")
CAMERA_NAME = b".?AVCCamera@@\0"
SHIP_SLOT = 0x1199678                   # in the exe: pointer to the ship
CAMERA_SLOT = 0x1199548                 # and to the camera
VIEW, SCALES, BACK = 80, 224, 284       # in the camera: view matrix, projection matrix, its last number
POS, UP, DIR, PHASE = 48, 72, 84, 216   # in the ship
LANDED = 5                              # the PHASE while walking in a city
HEAD = 220
HP_MAX, HP, SHIELD, MAP = 144, 148, 156, 172      # counted from the character ID
NATION = 30                                        # u8, after the kind of gear
INFO = 176
OBJECT = 0x6000
CHUNK = 4 << 20
LOOK_AGAIN = 5.0                        # seconds until a pointer that was not found is looked for again


class GameError(Exception):
    """The message is shown to the user."""


class AntiCheatActive(GameError):
    """Nothing is opened and no other way is tried."""


def find_all(blob, pattern, align=1):
    at = blob.find(pattern)
    while at >= 0:
        if at % align == 0:
            yield at
        at = blob.find(pattern, at + 1)


def _pointer(mem, address):
    return struct.unpack("<Q", mem.read(address, 8))[0]


def _is_address(p):
    return 0x10000 <= p < 0x7FFFFFFF0000 and not p & 7


def is_a(mem, base, size, address, name=CLASS_NAME):
    """True if the object at address says this is its own class."""
    def inside(p, room):
        return base <= p <= base + size - room

    if not _is_address(address):
        return False
    vtable = _pointer(mem, address)
    if not inside(vtable - 8, 8):
        return False
    locator = _pointer(mem, vtable - 8)
    if not inside(locator, 24):
        return False
    info = struct.unpack("<6I", mem.read(locator, 24))
    return ((info[0], info[1], info[5]) == (1, 0, locator - base) and inside(base + info[3], 64)
            and mem.read(base + info[3] + 16, len(name)) == name)


def find_vtables(image, base, name=CLASS_NAME):
    out = set()
    for name_at in find_all(image, name):
        for hit in find_all(image, struct.pack("<I", name_at - 16), 4):
            col = hit - 12
            if col < 0 or col + 24 > len(image):
                continue
            info = struct.unpack_from("<6I", image, col)
            if (info[0], info[1], info[5]) == (1, 0, col):
                out.update(base + p + 8 for p in find_all(image, struct.pack("<Q", base + col), 8))
    return out


def find_objects(mem, name=CLASS_NAME, slot=SHIP_SLOT):
    """Yields lists of addresses of a class's objects, from the quickest way of looking to the slowest."""
    base, size = mem.module()
    known = _pointer(mem, base + slot)
    if is_a(mem, base, size, known, name):
        yield [known]
    image = b"".join(mem.read(base + o, min(CHUNK, size - o)) for o in range(0, size, CHUNK))
    starts = {struct.pack("<Q", v) for v in find_vtables(image, base, name)}
    if not starts:
        raise GameError("This client does not have the class name to search for.")
    pointers = {p for p in array("Q", image[:len(image) // 8 * 8])
                if _is_address(p) and not base <= p < base + size}
    yield [p for p in pointers if mem.read(p, 8) in starts]
    found = []
    for start, length in mem.heap_regions():
        for off in range(0, length, CHUNK):
            blob = mem.read(start + off, min(CHUNK, length - off))
            for pattern in starts:
                found += [start + off + i for i in find_all(blob, pattern, 8)]
    yield found


def slot(mem, known, name):
    """Address of the exe's pointer to its one object of this class. known: where it was in the client last measured."""
    base, size = mem.module()
    # With the ship in its place it is that client, and then an empty place only means that there is no such object now.
    if any(is_a(mem, base, size, _pointer(mem, base + at), of) for at, of in ((known, name), (SHIP_SLOT, CLASS_NAME))):
        return base + known
    found = mem.__dict__.setdefault("slots", {})
    at, again = found.get(name, (None, 0.0))
    if not at and time.monotonic() >= again:
        image = b"".join(mem.read(base + o, min(CHUNK, size - o)) for o in range(0, size, CHUNK))
        starts = {struct.pack("<Q", v) for v in find_vtables(image, base, name)}
        for i, p in enumerate(array("Q", image[:len(image) // 8 * 8])):
            if starts and _is_address(p) and not base <= p < base + size and mem.read(p, 8) in starts:
                at = base + 8 * i
                break
        found[name] = at, time.monotonic() + LOOK_AGAIN
    return at or base + known


def _vector(blob, at):
    v = struct.unpack_from("<3f", blob, at)
    return v if all(map(math.isfinite, v)) else None


def _is_unit(v):
    return v is not None and abs(math.sqrt(sum(c * c for c in v)) - 1) < 0.02


def _straightened(up, direction):
    """up with length 1 and square to direction, or None if it is no such thing.

    In fast turns the game leaves it shorter (seen: 0.40), and not square while it takes off (seen: 0.23).
    """
    length = math.sqrt(sum(c * c for c in up)) if up else 0.0
    if not 0.01 < length < 1.02 or not _is_unit(direction):
        return None
    lean = sum(a * b for a, b in zip(up, direction)) / length
    if abs(lean) > 0.5:
        return None
    straight = math.sqrt(1 - lean * lean)
    return tuple((a / length - lean * b) / straight for a, b in zip(up, direction))


class Ship:
    """The player's own ship."""

    def __init__(self, mem, ident):
        self.mem, self.id, self.refused = mem, ident, ""     # refused: why read() gave None
        for ships in find_objects(mem):
            for address in ships:
                at = self._find_id(mem.read(address, OBJECT))
                if at is not None:
                    self.address, self.id_at, self.vtable = address, at, mem.read(address, 8)
                    return
        raise GameError("No ship for this character ID yet. Go into the game, and check the ID "
                        "(Mã nhân vật in the character window).")

    def _find_id(self, blob):
        for at in find_all(blob, struct.pack("<I", self.id), 4):
            if at + INFO <= len(blob):
                most, now = struct.unpack_from("<if", blob, at + HP_MAX)
                if most > 0 and 0 <= now <= most * 3:
                    return at
        return None

    def read(self):
        """The ship's State, or None if it is gone or being replaced (map change, leaving the game)."""
        head = self.mem.read(self.address, HEAD)
        info = self.mem.read(self.address + self.id_at, INFO)
        if head[:8] != self.vtable or struct.unpack_from("<I", info)[0] != self.id:
            self.refused = "the ship is not at its old place"
            return None
        most, hp = struct.unpack_from("<if", info, HP_MAX)
        shield, nation = struct.unpack_from("<f", info, SHIELD)[0], NATIONS.get(info[NATION], "")
        phase = struct.unpack_from("<I", head, PHASE)[0]
        pos, up, direction = _vector(head, POS), _vector(head, UP), _vector(head, DIR)
        placed = pos is not None and max(map(abs, pos)) <= 1e5
        up = _straightened(up, direction)
        if placed and phase == LANDED and not (up and _is_unit(direction)):
            direction, up = (0.0, 0.0, 0.0), (0.0, 1.0, 0.0)        # happens in the city; it is invisible then
            return State(pos, direction, up, hp, most, struct.unpack_from("<H", info, MAP)[0], phase, shield, nation)
        if not (placed and up and _is_unit(direction)):
            if hp > 0:
                self.refused = f"odd position or direction: {pos}, {direction}, {_vector(head, UP)}, state {phase}"
                return None
            # A dead ship is moved by the death animation. It is not steered, so only HP and state matter.
            pos, direction, up = pos if placed else (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 1.0, 0.0)
        return State(pos, direction, up, hp, most, struct.unpack_from("<H", info, MAP)[0],
                     phase, shield, nation)


class Camera:
    """The game's camera, only looked at."""

    def __init__(self, mem, quick=False):
        """quick: look only at its known place, because searching takes seconds."""
        self.mem = mem
        base, size = mem.module()
        if quick and not is_a(mem, base, size, _pointer(mem, slot(mem, CAMERA_SLOT, CAMERA_NAME)), CAMERA_NAME):
            raise GameError("The game's camera is not at its known place.")
        for cameras in find_objects(mem, CAMERA_NAME, CAMERA_SLOT):
            for address in cameras:
                self.address, self.vtable = address, mem.read(address, 8)
                if self.read():
                    return
        raise GameError("The game's camera was not found.")

    def read(self):
        """The View now, or None if the camera is gone or being changed."""
        blob = self.mem.read(self.address, SCALES + 64)
        if blob[:8] != self.vtable:
            return None
        view = View(struct.unpack_from("<16f", blob, VIEW), *struct.unpack_from("<f16xf", blob, SCALES),
                    *struct.unpack_from("<f", blob, BACK))
        return view if view.usable() else None


def connect(ident):
    """(memory, ship). Raises GameError with a message for the user. Windows only."""
    pids = find_pids(PROCESS)
    if not pids:
        raise GameError("Waiting for the game. Start SkyClient.")
    if len(pids) > 1:
        raise GameError(f"{len(pids)} games are running. Close all but one.")
    for name in ANTI_CHEAT:
        query = subprocess.run(["sc", "query", name], stdin=subprocess.DEVNULL,      # the exe has no console to inherit
                               capture_output=True, text=True, errors="replace",
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if "RUNNING" in query.stdout:
            raise AntiCheatActive(f"Off, because the anti-cheat service {name} is running.")
    mem = Memory(pids[0])
    try:
        return mem, Ship(mem, ident)
    except BaseException:
        mem.close()
        raise


class _Entry(ctypes.Structure):         # PROCESSENTRY32W; c_uint16 because wchar_t is 4 bytes off Windows
    _fields_ = [("dwSize", ctypes.c_uint32), ("cntUsage", ctypes.c_uint32), ("th32ProcessID", ctypes.c_uint32),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", ctypes.c_uint32),
                ("cntThreads", ctypes.c_uint32), ("th32ParentProcessID", ctypes.c_uint32),
                ("pcPriClassBase", ctypes.c_int32), ("dwFlags", ctypes.c_uint32), ("szExeFile", ctypes.c_uint16 * 260)]


def find_pids(process_name):
    if sys.platform != "win32":
        return []
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    k.CreateToolhelp32Snapshot.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
    for step in (k.Process32FirstW, k.Process32NextW):
        step.argtypes = [ctypes.c_void_p, ctypes.POINTER(_Entry)]
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    snapshot = k.CreateToolhelp32Snapshot(0x2, 0)
    if snapshot in (None, ctypes.c_void_p(-1).value):
        raise GameError(f"Cannot list running programs (error {ctypes.get_last_error()}).")
    try:
        entry, pids = _Entry(dwSize=ctypes.sizeof(_Entry)), []
        more = k.Process32FirstW(snapshot, ctypes.byref(entry))
        while more:
            name = bytes(entry.szExeFile).decode("utf-16-le", "replace").split("\0", 1)[0]
            if name.lower() == process_name.lower():
                pids.append(entry.th32ProcessID)
            more = k.Process32NextW(snapshot, ctypes.byref(entry))
        return pids
    finally:
        k.CloseHandle(snapshot)


class Memory:
    """Read-only view of the game's memory."""

    def __init__(self, pid):
        from ctypes import wintypes as w

        class Region(ctypes.Structure):
            _fields_ = [("base", ctypes.c_uint64), ("alloc", ctypes.c_uint64), ("alloc_protect", w.DWORD),
                        ("pad1", w.DWORD), ("size", ctypes.c_uint64), ("state", w.DWORD),
                        ("protect", w.DWORD), ("type", w.DWORD), ("pad2", w.DWORD)]

        self.pid, self._Region = pid, Region
        self._k = k = ctypes.WinDLL("kernel32", use_last_error=True)
        self._ps = ps = ctypes.WinDLL("psapi", use_last_error=True)
        k.OpenProcess.restype = w.HANDLE
        k.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
        k.CloseHandle.argtypes = [w.HANDLE]
        k.ReadProcessMemory.argtypes = [w.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
                                        ctypes.POINTER(ctypes.c_size_t)]
        k.VirtualQueryEx.restype = ctypes.c_size_t
        k.VirtualQueryEx.argtypes = [w.HANDLE, ctypes.c_void_p, ctypes.POINTER(Region), ctypes.c_size_t]
        ps.EnumProcessModulesEx.argtypes = [w.HANDLE, ctypes.POINTER(ctypes.c_void_p), w.DWORD,
                                            ctypes.POINTER(w.DWORD), w.DWORD]
        self._handle = k.OpenProcess(0x0010 | 0x0400, False, pid)       # VM_READ | QUERY_INFORMATION
        if not self._handle:
            raise GameError(f"Windows denied read access (error {ctypes.get_last_error()}). "
                            "If the game runs as administrator, run this as administrator too.")

    def close(self):
        if self._handle:
            self._k.CloseHandle(self._handle)
            self._handle = None

    def _raw(self, address, size):
        buf, got = ctypes.create_string_buffer(size), ctypes.c_size_t(0)
        self._k.ReadProcessMemory(self._handle, address, buf, size, ctypes.byref(got))
        return buf.raw if got.value == size else None

    def read(self, address, size):
        whole = self._raw(address, size)
        if whole is not None:
            return whole
        out, end = [], address + size           # unreadable pages come back as zeros
        while address < end:
            n = min(0x1000 - address % 0x1000, end - address)
            out.append(self._raw(address, n) or bytes(n))
            address += n
        return b"".join(out)

    def module(self):
        """(base, size) of the exe."""
        from ctypes import wintypes as w
        mod, need = ctypes.c_void_p(), w.DWORD()
        if not self._ps.EnumProcessModulesEx(self._handle, ctypes.byref(mod), ctypes.sizeof(mod),
                                             ctypes.byref(need), 3) or not mod.value:
            raise GameError(f"Cannot list the game's modules (error {ctypes.get_last_error()}).")
        head = self.read(mod.value, 0x1000)
        pe = struct.unpack_from("<I", head, 0x3C)[0]
        if pe > 0xF00 or struct.unpack_from("<H", head, pe + 24)[0] != 0x20B:
            raise GameError("Only the 64-bit client is supported.")
        return mod.value, struct.unpack_from("<I", head, pe + 24 + 56)[0]

    def heap_regions(self):
        address, m = 0x10000, self._Region()
        while address < 0x7FFFFFFF0000 and self._k.VirtualQueryEx(self._handle, address, ctypes.byref(m),
                                                                  ctypes.sizeof(m)):
            if m.state == 0x1000 and m.type == 0x20000 and m.protect == 0x04:   # committed, private, read/write
                yield m.base, m.size
            address = m.base + m.size
