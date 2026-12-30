"""THROWAWAY SPIKE: reads what is in the bag, and in which cell. It presses nothing and only reads the game.

    python spike/bag.py

It takes the character ID from AceTrainer's settings; otherwise add  --id 12345
Follow the steps it prints. F10 ends it.

As in ao-4.6: the ship points to a CStoreData, which has maps of CItemInfo. An item says its number, how many there are
and its cell (100 is the first cell, 10 cells in a row). The live client may differ, so every change is written down.
"""
import argparse
import struct
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from acetrainer import game                                     # noqa: E402
from acetrainer.game import GameError, connect                  # noqa: E402
from missile import Weapons, f10, no_freezing, saved_id         # noqa: E402

SHIP = 0x10000          # bytes of the ship searched for the store
STORE = 0x800           # bytes of the store searched for maps
ITEM = 128              # bytes read of each item
UID, NUM, INFO, OWNER, COUNT, CELL = 16, 24, 32, 40, 52, 56     # in an item, expected
FIRST, ROW = 100, 10
WINDOW = 0x400          # bytes read of the bag window object
BAR = 0x100             # and of its scroll bar
STEPS = """
In the game, slowly, one after another:
  1. Open the bag (I), on the star tab.
  2. Turn the mouse wheel over the bag until it is at the very TOP.
  3. Then until it is at the very BOTTOM. The access card should be visible, as the last item.
  4. Click the access card ONCE. Not a double click, that would use it.
  5. Click the tab ALL, and then the star tab again.
  6. Move the whole bag window a little.
  7. Press F10.
"""


class Bag:
    def __init__(self, mem, ship):
        self.mem, self.ship, self.how = mem, ship, "not found"
        self.kinds = Weapons(mem)               # for its class names
        self.store = self.maps = None

    def kind(self, address):
        return self.kinds.class_of(game._pointer(self.mem, address)) if game._is_address(address) else None

    def find(self):
        """Through the ship, else by searching the whole game (slow)."""
        for i, p in enumerate(struct.unpack(f"<{SHIP // 8}Q", self.mem.read(self.ship, SHIP))):
            if self.kind(p) == "StoreData":
                self.store = p
                self.maps = [at for at in range(8, STORE - 8, 8) if self._walk(p + at)]
                if self.maps:
                    self.how = f"ship+{8 * i} -> store, maps at {[f'+{m}' for m in self.maps]}"
                    return True
        found = []
        try:
            for found in game.find_objects(self.mem, b".?AVCItemInfo@@\0", 0):
                pass
        except GameError as e:
            self.how = f"not found: {e}"
            return False
        self.loose = found
        self.how = f"by searching, {len(found)} items" + (", the store was found without maps" if self.store else "")
        return bool(found)

    def _walk(self, at):
        """The items in a std::map at this place, or []."""
        head, size = struct.unpack("<2Q", self.mem.read(at, 16))
        if not game._is_address(head) or not 0 < size < 2000 or self.mem.read(head, 32)[25] != 1:
            return []
        out, seen, todo = [], {head}, [struct.unpack("<Q", self.mem.read(head + 8, 8))[0]]
        while todo and len(seen) <= size + 1:
            node = todo.pop()
            if node in seen or not game._is_address(node):
                continue
            seen.add(node)
            blob = self.mem.read(node, 48)
            if blob[25]:
                continue
            left, _, right = struct.unpack_from("<3Q", blob)
            todo += [left, right]
            item = struct.unpack_from("<Q", blob, 40)[0]
            if self.kind(item) != "ItemInfo":
                return []
            out.append(item)
        return out

    def read(self):
        """{unique number: bytes of the item}"""
        items = {i for m in self.maps for i in self._walk(self.store + m)} if self.maps else self.loose
        blobs = [self.mem.read(i, ITEM) for i in items]
        return {struct.unpack_from("<Q", b, UID)[0]: b for b in blobs if any(b)}

    def name(self, blob):
        """The longest text at the start of the item's description. Vietnamese may look broken."""
        info = struct.unpack_from("<Q", blob, INFO)[0]
        raw = self.mem.read(info, 256) if game._is_address(info) else b""
        texts = "".join(chr(c) if c >= 32 else "\0" for c in raw).split("\0")
        return max(texts, key=len)[:40] if texts else ""


def numbers(blob):
    return struct.unpack(f"<{len(blob) // 4}i", blob)


def changes(old, new):
    """'+56: 100 -> 101' for every number that is not the same."""
    return ", ".join(f"+{4 * i}: {a} -> {b}" for i, (a, b) in enumerate(zip(numbers(old), numbers(new))) if a != b)


def describe(bag, blob):
    num, count, cell = (struct.unpack_from("<i", blob, at)[0] for at in (NUM, COUNT, CELL))
    place = f"row {(cell - FIRST) // ROW + 1}, column {(cell - FIRST) % ROW + 1}" if FIRST <= cell < 1100 else "not in a cell"
    return f"item {num}  x{count}  cell {cell} ({place})  {bag.name(blob)!r}"


def small(blob):
    """'+36: 546' for each number that could be a place on the screen, a tab or a scroll position."""
    return ", ".join(f"+{4 * i}: {n}" for i, n in enumerate(numbers(blob)) if 0 < n < 4000)


def bars_of(bag, window):
    """The scroll bars a bag window object points to."""
    return [p for p in struct.unpack(f"<{WINDOW // 8}Q", bag.mem.read(window, WINDOW)) if bag.kind(p) == "INFArenaScrollBar"]


def bare(blob):
    """The bytes without the account and character number."""
    return (blob[:OWNER] + bytes(8) + blob[OWNER + 8:]).hex()


class Mouse:
    """Where the left button goes down and up in the game window."""

    def __init__(self, pid):
        import ctypes
        from ctypes import wintypes as w
        from acetrainer.pad import Pad
        self.pad, self._c, self._w, self.was = Pad(pid), ctypes, w, False
        self.state = ctypes.WinDLL("user32").GetAsyncKeyState
        self.state.restype = ctypes.c_short

    def take(self):
        """'down at 383, 573 of 1008 x 729', or None."""
        down = bool(self.state(1) & 0x8000)
        if down == self.was:
            return None
        self.was, area, p = down, self.pad.area(), self._w.POINT()
        if not area:
            return None
        self.pad._u.GetCursorPos(self._c.byref(p))
        return f"{'down' if down else 'up'} at {p.x - area[0]}, {p.y - area[1]} of {area[2]} x {area[3]}"


def watch(bag, mouse, stop, windows=(), now=time.monotonic, sleep=time.sleep, say=print, seconds=600):
    """Runs until F10. Returns the lines of the report."""
    start, out = now(), []

    def note(text, show=True):
        out.append(f"{now() - start:6.1f}  {text}")
        if show:
            say(out[-1])
    items, read_at = bag.read(), 0.0
    out.append(f"bag found: {bag.how}")
    out += [describe(bag, b) for b in sorted(items.values(), key=lambda b: struct.unpack_from("<i", b, CELL)[0])]
    in_bag = [b for b in items.values() if struct.unpack_from("<i", b, CELL)[0] >= FIRST]
    if in_bag:                                      # the player says the card is the last one
        last = max(in_bag, key=lambda b: struct.unpack_from("<i", b, CELL)[0])
        out += ["last item: " + describe(bag, last), "raw last " + bare(last)]
    out += ["raw " + bare(b) for b in list(items.values())[:3]]
    bars = [b for w in windows for b in bars_of(bag, w)]
    out += [f"bag window {i}: {small(bag.mem.read(w, WINDOW))}" for i, w in enumerate(windows)]
    out += [f"scroll bar {i}: {small(bag.mem.read(b, BAR))}" for i, b in enumerate(bars)]
    rolled = {b: bag.mem.read(b, BAR) for b in bars}
    say(f"Found {len(items)} items.\n{STEPS}")
    was = {w: bag.mem.read(w, WINDOW) for w in windows}
    while not stop() and now() - start < seconds:
        press = mouse.take()
        if press:
            note("mouse " + press, False)
        if press and press.startswith("up"):        # the window object also follows the mouse, so only look at rest
            sleep(0.3)
            for w in windows:
                new = bag.mem.read(w, WINDOW)
                if new != was[w]:
                    note(f"bag window {changes(was[w], new)[:600]}", False)
                was[w] = new
        if now() >= read_at:
            read_at = now() + 0.2
            for i, b in enumerate(bars):
                blob = bag.mem.read(b, BAR)
                if blob != rolled[b]:
                    note(f"scroll bar {i} {changes(rolled[b], blob)[:400]}", False)
                rolled[b] = blob
            new = bag.read()
            if new:                                 # else a map change: nothing to compare
                for uid in new.keys() | items.keys():
                    if uid not in new:
                        note("gone: " + describe(bag, items[uid]))
                    elif uid not in items:
                        note("new: " + describe(bag, new[uid]))
                    elif new[uid] != items[uid]:
                        note(f"{describe(bag, new[uid])}   [{changes(items[uid], new[uid])}]")
                items = new
        sleep(0.01)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--id", type=int, default=saved_id(), help="character ID; usually taken from AceTrainer")
    args = ap.parse_args()
    if sys.platform != "win32":
        sys.exit("Run this on the Windows PC where the game is.")
    if not args.id:
        sys.exit("Add your character ID:  python spike/bag.py --id 12345")
    print("Watching only, it presses nothing. Looking for the bag, this can take a minute...")
    try:
        mem, ship = connect(args.id)
    except GameError as e:
        sys.exit(str(e))
    thaw, lines, file = no_freezing(), [], Path("bag_report.txt").resolve()
    try:
        bag = Bag(mem, ship.address)
        if not bag.find():
            lines = [f"bag {bag.how}"]
        else:
            windows = []
            try:
                for windows in game.find_objects(mem, b".?AVCINFInvenItem@@\0", 0):
                    pass
            except GameError:
                pass
            lines = [f"bag windows: {len(windows)}"] + watch(bag, Mouse(mem.pid), f10(), windows[:2])
    finally:
        thaw()
        mem.close()
    file.write_text("\n".join(lines), "utf-8")
    print(f"\nSaved as {file}\nPlease send that whole file.")


if __name__ == "__main__":
    main()
