"""THROWAWAY SPIKE: does writing position to SkyClient's memory teleport the ship?

    cd AceTrainer
    python spike/teleport_test.py --id 12345
    python spike/teleport_test.py --id 12345 --target 1000,500,2000
    python spike/teleport_test.py --id 12345 --offset 500,0,0

Default: shifts the ship 500 units along the current X axis.
Reads before, writes, waits 0.3 s, reads back. Prints before/after and result.
Stops if a known anti-cheat service is running.
"""
import argparse
import ctypes
import math
import os
import struct
import subprocess
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from acetrainer.game import find_pids, Ship, Memory, GameError, POS, PROCESS, ANTI_CHEAT

_VM_READ  = 0x0010
_VM_WRITE = 0x0020
_VM_OP    = 0x0008
_QUERY    = 0x0400
_WRITE_RIGHTS = _VM_READ | _VM_WRITE | _VM_OP | _QUERY


def _write_pos(pid, address, x, y, z):
    """Write (x, y, z) as 3×f32 at address in process pid. Returns True on success."""
    from ctypes import wintypes as w
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = w.HANDLE
    k.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
    k.WriteProcessMemory.argtypes = [w.HANDLE, ctypes.c_void_p, ctypes.c_void_p,
                                     ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
    k.CloseHandle.argtypes = [w.HANDLE]

    handle = k.OpenProcess(_WRITE_RIGHTS, False, pid)
    if not handle:
        print(f"OpenProcess failed: Windows error {ctypes.get_last_error()}")
        return False
    try:
        buf = ctypes.create_string_buffer(struct.pack("<3f", x, y, z))
        written = ctypes.c_size_t(0)
        ok = k.WriteProcessMemory(handle, ctypes.c_void_p(address), buf, 12, ctypes.byref(written))
        if not ok or written.value != 12:
            print(f"WriteProcessMemory failed: error {ctypes.get_last_error()}, wrote {written.value}/12 bytes")
            return False
        return True
    finally:
        k.CloseHandle(handle)


def _parse_xyz(s):
    parts = s.split(",")
    if len(parts) != 3:
        raise argparse.ArgumentTypeError("need exactly 3 comma-separated numbers")
    try:
        return tuple(float(p) for p in parts)
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e))


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--id", type=int, required=True, metavar="ID", help="character ID")
    group = p.add_mutually_exclusive_group()
    group.add_argument("--target", type=_parse_xyz, metavar="X,Y,Z",
                       help="absolute destination")
    group.add_argument("--offset", type=_parse_xyz, metavar="DX,DY,DZ",
                       help="offset from current position (default: 500,0,0)")
    args = p.parse_args()

    for name in ANTI_CHEAT:
        q = subprocess.run(["sc", "query", name], capture_output=True, text=True,
                           errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if "RUNNING" in q.stdout:
            print(f"Stopped: anti-cheat service {name} is running.")
            return 1

    pids = find_pids(PROCESS)
    if not pids:
        print("Game not running.")
        return 1
    if len(pids) > 1:
        print(f"{len(pids)} game instances. Close all but one.")
        return 1
    pid = pids[0]

    mem = Memory(pid)
    try:
        ship = Ship(mem, args.id)
    except GameError as e:
        print(e)
        mem.close()
        return 1

    state = ship.read()
    if state is None:
        print(f"Cannot read ship state: {ship.refused}")
        mem.close()
        return 1

    if state.hp <= 0:
        print("Ship is dead — no teleport. Respawn first.")
        mem.close()
        return 1

    px, py, pz = state.pos
    print(f"Before:  pos=({px:.1f}, {py:.1f}, {pz:.1f})  map={state.map}  hp={state.hp:.0f}")

    if args.target:
        tx, ty, tz = args.target
    else:
        dx, dy, dz = args.offset if args.offset else (500.0, 0.0, 0.0)
        tx, ty, tz = px + dx, py + dy, pz + dz

    intended = math.sqrt((tx - px) ** 2 + (ty - py) ** 2 + (tz - pz) ** 2)
    print(f"Writing: pos=({tx:.1f}, {ty:.1f}, {tz:.1f})  distance={intended:.1f}")

    if not _write_pos(pid, ship.address + POS, tx, ty, tz):
        mem.close()
        return 1

    time.sleep(0.3)

    state2 = ship.read()
    if state2 is None:
        print(f"Read-back failed: {ship.refused}")
        mem.close()
        return 1

    ax, ay, az = state2.pos
    moved = math.sqrt((ax - px) ** 2 + (ay - py) ** 2 + (az - pz) ** 2)
    print(f"After:   pos=({ax:.1f}, {ay:.1f}, {az:.1f})  moved={moved:.1f} units")

    if moved < 10:
        print("RESULT: position unchanged — game ignored or snapped back the write.")
    elif abs(moved - intended) < 50:
        print("RESULT: teleport landed.")
    else:
        print(f"RESULT: moved {moved:.0f} of {intended:.0f} units — partial, or ship drifted in 0.3 s.")

    mem.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
