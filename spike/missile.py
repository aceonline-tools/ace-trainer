"""THROWAWAY SPIKE: watches the missiles that fly at you. It presses nothing and only reads the game.

    python spike/missile.py

It takes the character ID from AceTrainer's settings; otherwise add  --id 12345
Let monsters shoot missiles at you. F10 ends it; that is the only key it looks at.

How it finds them: the game keeps everything that was fired in one linked list, below its scene object. Each entry
says who fired it, at whom, where it is and where it is heading (ao-4.6 Weapon.h and AtumNode.h).
"""
import argparse
import json
import math
import os
import struct
import sys
import time
from collections import Counter, deque
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from acetrainer import game                         # noqa: E402
from acetrainer.game import GameError, connect      # noqa: E402
from acetrainer.pilot import off_by, unit           # noqa: E402

SCENE_NAME, SCENE_SLOT = b".?AVCSceneData@@\0", 0x10268F8
ROOT_NAME = b".?AVCWeapon@@\0"                      # the list hangs below a plain CWeapon
NEXT, CHILD, TARGET = 16, 24, 56                    # in an entry, as in ao-4.6; LINKS and learn() cover other layouts
LINKS = (8, 16, 24, 32, 40)
UNITS = ("ShuttleChild", "MonsterData", "EnemyData")
ENTRY = 0x200                                       # bytes read of each entry
SHIP = 0x10000                                      # bytes of the ship searched for the game's own missile counter
SHIELD = 156                                        # in the ship, counted from the character ID; HP is at 148
STEP = 0.04
HIT_AT = 30.0                                       # metres from the ship's centre
HOMING = ("Missile", "Rocket")
F10 = 0x79


class Weapons:
    """The game's list of everything that was fired."""

    def __init__(self, mem):
        self.mem, self.names = mem, {}
        self.base, self.size = mem.module()
        self.root, self.how, self.votes, self.wandered = None, "", Counter(), False

    def class_of(self, vtable):
        """'WeaponMissileData' for the vtable of CWeaponMissileData, or None if it is no such thing."""
        if vtable not in self.names:
            self.names[vtable] = self._class_of(vtable)
        return self.names[vtable]

    def _class_of(self, vtable):
        def inside(p):
            return self.base <= p < self.base + self.size - 64
        if vtable & 7 or not inside(vtable - 8):
            return None
        locator = struct.unpack("<Q", self.mem.read(vtable - 8, 8))[0]
        if not inside(locator):
            return None
        info = struct.unpack("<6I", self.mem.read(locator, 24))
        if (info[0], info[5]) != (1, locator - self.base) or not inside(self.base + info[3]):
            return None
        name = self.mem.read(self.base + info[3] + 16, 48).split(b"\0")[0]
        return name[5:-2].decode("ascii", "replace") if name.startswith(b".?AVC") else None

    def _is_root(self, address):
        return game._is_address(address) and self.class_of(game._pointer(self.mem, address)) == "Weapon"

    def find(self):
        """Look for the start of the list: in the scene, else everywhere (slow)."""
        try:
            for scenes in game.find_objects(self.mem, SCENE_NAME, SCENE_SLOT):
                for scene in scenes:
                    for p in struct.unpack("<256Q", self.mem.read(scene, 2048)):
                        if self._is_root(p):
                            self.root, self.how = p, "in the scene"
                            return True
                break                               # the scene was found, but not the list in it
        except GameError:
            pass
        for roots in game.find_objects(self.mem, ROOT_NAME, SCENE_SLOT):
            for p in roots:
                if self._is_root(p) and any(struct.unpack("<4Q", self.mem.read(p + 8, 32))):
                    self.root, self.how = p, "by searching"
                    return True
        return False

    def read(self):
        """[(address, class name, bytes)], or None if the list is not there any more."""
        if self.root is None or not self._is_root(self.root):
            self.root = None
            return None
        return self._walk() or self._wander()

    def _wander(self):
        """Follow every link instead of the expected ones, in case this client has them in another order."""
        out, seen, todo = [], {self.root}, [self.root]
        while todo and len(seen) < 400:
            blob = self.mem.read(todo.pop(), ENTRY)
            for link in LINKS:
                p = struct.unpack_from("<Q", blob, link)[0]
                if game._is_address(p) and p not in seen:
                    entry = self.mem.read(p, ENTRY)
                    name = self.class_of(struct.unpack_from("<Q", entry)[0])
                    if name and "Weapon" in name:
                        seen.add(p)
                        todo.append(p)
                        out.append((p, name, entry))
        self.wandered = self.wandered or bool(out)
        return out

    def learn(self, entries):
        """Where an entry keeps its target: right after its attacker, and both are ships or monsters."""
        for _, _, blob in entries:
            if sum(self.votes.values()) > 300:
                return
            kinds = [game._is_address(p) and self.class_of(game._pointer(self.mem, p)) in UNITS
                     for p in struct.unpack("<64Q", blob)]
            for i in range(5, 40):
                if kinds[i] and kinds[i + 1]:
                    self.votes[8 * i + 8] += 1

    def target(self):
        return self.votes.most_common(1)[0][0] if self.votes else TARGET

    def _walk(self):
        out, seen = [], set()
        at = game._pointer(self.mem, self.root + CHILD)
        while game._is_address(at) and at not in seen and len(seen) < 400:
            seen.add(at)
            blob = self.mem.read(at, ENTRY)
            name = self.class_of(struct.unpack_from("<Q", blob)[0])
            if name is None:                        # deleted just now
                break
            out.append((at, name, blob))
            at = struct.unpack_from("<Q", blob, NEXT)[0]
        return out


def words(side, above):
    """Where something is, from degrees to the right and up as seen from the ship."""
    angle = math.hypot(side, above)
    out = ["ahead" if angle < 60 else "behind" if angle > 120 else ""]
    if 15 < angle < 165:
        out += ["right" if side > 0 else "left"] if abs(side) > angle * 0.4 else []
        out += ["above" if above > 0 else "below"] if abs(above) > angle * 0.4 else []
    return " ".join(w for w in out if w)


class Track:
    """One missile from the first time it was seen to the last."""

    def __init__(self, name, attacker, now):
        self.name, self.attacker, self.began = name, attacker, now
        self.rows, self.lost_at, self.ended, self.where = [], None, None, ""     # rows: (time, distance, closing speed)
        self.guesses, self.agree, self.speeds, self.pos = [], [], [], None

    def add(self, now, pos, heading, ship):
        away = math.dist(pos, ship.pos)
        before = next((r for r in reversed(self.rows) if now - r[0] >= 0.2), self.rows[0] if self.rows else None)
        closing = (before[1] - away) / (now - before[0]) if before and now > before[0] else None
        if self.pos and now > self.rows[-1][0]:
            moved = [a - b for a, b in zip(pos, self.pos)]
            far = math.hypot(*moved)
            if far > 1:
                self.speeds.append(far / (now - self.rows[-1][0]))
                self.agree.append(sum(a * b for a, b in zip(moved, heading)) / far)
        self.pos = pos
        self.rows.append((now, away, closing))
        self.where = words(*off_by(ship.dir, ship.up, unit([a - b for a, b in zip(pos, ship.pos)]) or ship.dir))
        self.first_where = getattr(self, "first_where", self.where)
        if self.left():
            self.guesses.append((now, now + self.left()))

    def left(self):
        """Seconds until it hits, or None if it is not getting closer."""
        _, away, closing = self.rows[-1]
        return max(0.0, away - HIT_AT) / closing if closing and closing > 5 else None


class Study:
    """Everything learned from the readings. No Windows code."""

    def __init__(self):
        self.tracks, self.done, self.kinds, self.target_at = {}, [], Counter(), Counter()
        self.life = deque(maxlen=20000)
        self.samples, self.counts, self.most, self.own = 0, [], 0, 0
        self.ints, self.last_ship = {}, b""
        self.raw, self.everything, self.in_list, self.at_ship = [], {}, Counter(), 0
        self.ship_address = 0

    def add(self, now, ship, address, life, entries, ship_bytes, target_at=TARGET):
        """ship: State; address: of the ship; life: HP + shield."""
        self.ship_address, self.in_list = address, Counter(name for _, name, _ in entries)
        self.life.append((now, life))
        me, seen = struct.pack("<Q", address), set()
        aimed = 0
        for at, name, blob in entries:
            self.everything.setdefault(name, set()).add(at)
            if sum(n == name for n, _ in self.raw) < 4 and len(self.raw) < 24:
                self.raw.append((name, blob))
            attacker, target = struct.unpack_from("<2Q", blob, target_at - 8)
            for found in game.find_all(blob[8:], me, 8):
                self.target_at[found + 8] += 1
            if attacker == address:
                self.own += (at, "own") not in self.kinds
                self.kinds[(at, "own")] = 1
                continue
            old = self.tracks.get(at)
            if old and (old.name, old.attacker) != (name, attacker):
                self._end(at, now)                  # another one at the same place in memory
                old = None
            if old is None:
                if target != address:
                    continue
                old = self.tracks[at] = Track(name, attacker, now)
                self.raw_aimed = getattr(self, "raw_aimed", [])
                if len(self.raw_aimed) < 6:
                    self.raw_aimed.append((name, blob))
            pos, heading = struct.unpack_from("<3f", blob, target_at + 8), struct.unpack_from("<3f", blob, target_at + 56)
            if not all(math.isfinite(v) and abs(v) < 1e5 for v in (*pos, *heading)):
                continue
            seen.add(at)
            if target == address:
                aimed += any(w in name for w in HOMING)
            elif old.lost_at is None:
                old.lost_at = now                   # the game took the target away: it has hit, or it was dodged
            if old.lost_at is None:
                old.add(now, pos, heading, ship)
        for at in [at for at in self.tracks if at not in seen]:
            self._end(at, now)
        self.most = max(self.most, aimed)
        self.counts.append(aimed)
        self.at_ship = sum(t.lost_at is None for t in self.tracks.values())
        self._look_for_counter(ship_bytes)
        self.samples += 1

    def _end(self, at, now):
        track = self.tracks.pop(at)
        track.ended = track.lost_at or now
        self.done.append(track)

    def _look_for_counter(self, blob):
        """Remember when each small number in the ship changed."""
        if blob == self.last_ship:
            return
        for block in range(0, len(blob), 256):
            new, old = blob[block:block + 256], self.last_ship[block:block + 256]
            if new == old:
                continue
            for i, value in enumerate(struct.unpack(f"<{len(new) // 4}i", new)):
                if old and old[4 * i:4 * i + 4] == new[4 * i:4 * i + 4]:
                    continue
                changes = self.ints.setdefault(block + 4 * i, [])
                if changes is None:
                    continue
                if 0 <= value <= 60:
                    changes.append((self.samples, value))
                else:
                    self.ints[block + 4 * i] = None         # not a count of missiles; do not keep it
        self.last_ship = blob

    def counters(self):
        """[(share of readings that fit, place, highest value)] for the number of missiles, then for yes or no."""
        out = ([], [])
        if not any(self.counts):
            return out
        busy = [i for i, n in enumerate(self.counts) if n or any(self.counts[max(0, i - 25):i + 25])]
        for place, changes in self.ints.items():
            if not changes or len(changes) < 2:
                continue
            values = [v for _, v in changes]
            series, at, value = [], 0, 0
            for i in range(self.samples):
                while at < len(changes) and changes[at][0] <= i:
                    value, at = changes[at][1], at + 1
                series.append(value)
            for found, wanted in zip(out, (lambda n: n, lambda n: int(n > 0))):
                fit = sum(series[i] == wanted(self.counts[i]) for i in busy) / len(busy)
                if fit > 0.6:
                    found.append((round(fit, 3), place, max(values)))
        return tuple(sorted(found, reverse=True)[:5] for found in out)

    def damage(self, track):
        """HP and shield lost around the end of a missile."""
        end = track.ended
        near = [(t, v) for t, v in self.life if end - 0.3 <= t <= end + 1.0]
        return sum(max(0.0, a[1] - b[1]) for a, b in zip(near, near[1:]))

    def now_text(self, now):
        """One line for the console."""
        coming = [t for t in self.tracks.values() if t.rows and t.lost_at is None and any(w in t.name for w in HOMING)]
        if not coming:
            shots = ", ".join(f"{n} {name}" for name, n in self.in_list.most_common(4)) or "none"
            return f"No missile at you. Shots in the game now: {shots}. Aimed at you: {self.at_ship}."
        near = min(coming, key=lambda t: t.rows[-1][1])
        left = near.left()
        return (f"{len(coming)} missile{'s' if len(coming) > 1 else ''}, nearest {near.where}, {near.rows[-1][1]:.0f} m, "
                + (f"{left:.1f} s" if left is not None else "not getting closer"))

    def report(self, how, weapons=None, counters=True):
        out = [f"list found: {how or 'no'}   readings: {self.samples}   "
               f"own shots: {self.own}   most missiles at once: {self.most}",
               f"target field at: {self.target_at.most_common(4)} (expected {TARGET})"]
        if weapons:
            out.append(f"target field used: {weapons.target()}, votes {weapons.votes.most_common(4)}, links "
                       f"{'followed all' if weapons.wandered else 'as expected'}")
        out.append(f"all shots seen by kind: { {name: len(places) for name, places in self.everything.items()} }")
        for title, found in zip(("game's own counter", "game's own warning"), self.counters() if counters else ()):
            out.append(f"{title}: " + (", ".join(f"ship+{p} fits {f:.0%}, highest {m}" for f, p, m in found) or "not found"))
        done = self.done + [t for t in self.tracks.values()]
        out.append(f"shots at you by kind: {dict(Counter(t.name for t in done))}")
        homing = [t for t in done if t.ended and t.rows and any(w in t.name for w in HOMING)]
        out.append("\nkind | seen s | from | first m | last m | speed m/s | direction fits | guess 1 s before was off by "
                   "| target dropped | damage")
        for t in homing:
            early = [g for at, g in t.guesses if 0.8 <= t.ended - at <= 1.2]
            speed = sum(t.speeds) / len(t.speeds) if t.speeds else 0
            agree = sum(t.agree) / len(t.agree) if t.agree else 0
            out.append(f"{t.name} | {t.ended - t.began:.1f} | {t.first_where} | {t.rows[0][1]:.0f} | {t.rows[-1][1]:.0f} | "
                       f"{speed:.0f} | {agree:.2f} | " + (f"{early[0] - t.ended:+.2f} s" if early else "-")
                       + f" | {'yes' if t.lost_at else 'no'} | {self.damage(t):.0f}")
        out.append(f"\nraw entries: ship at {self.ship_address:x}")
        if weapons and weapons.root:
            out.append(f"root {weapons.mem.read(weapons.root, 128).hex()}")
        out += [f"aimed {name} {blob.hex()}" for name, blob in getattr(self, "raw_aimed", [])]
        out += [f"{name} {blob.hex()}" for name, blob in self.raw]
        return "\n".join(out)


def f10():
    """A function that says whether F10 is held down."""
    import ctypes
    state = ctypes.WinDLL("user32").GetAsyncKeyState
    state.restype = ctypes.c_short
    return lambda: bool(state(F10) & 0x8000)


def no_freezing():
    """Clicking into a console selects text, and Windows then halts the program at its next print. Turn that off
    for this console. Returns a function that puts it back."""
    import ctypes
    k = ctypes.WinDLL("kernel32")
    k.GetStdHandle.restype = ctypes.c_void_p
    k.GetConsoleMode.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
    k.SetConsoleMode.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    console, mode = k.GetStdHandle(ctypes.c_uint32(-10 & 0xFFFFFFFF)), ctypes.c_uint32()
    if not k.GetConsoleMode(console, ctypes.byref(mode)):
        return lambda: None
    k.SetConsoleMode(console, mode.value & ~0x0040 | 0x0080)
    return lambda: k.SetConsoleMode(console, mode.value | 0x0080)


def watch(ident, study, stop, connect=connect, now=time.monotonic, sleep=time.sleep, say=print, seconds=900,
          save=lambda text: None):
    """Runs until F10. save(text) gets the report now and then, and at the end. Returns how the list was found."""
    mem = ship = weapons = said = None
    how, read_at, said_at, find_at, end = "", 0.0, 0.0, 0.0, now() + seconds
    saved_at = now()
    try:
        while not stop() and now() < end:
            t = now()
            if t >= read_at:
                read_at = t + STEP
                try:
                    if ship is None:
                        mem, ship = connect(ident)
                        weapons, find_at = Weapons(mem), 0.0
                        say("Connected. Let missiles come at you. F10 ends it.")
                    state = ship.read()
                    if state is None and "old place" in ship.refused:
                        mem.close()
                        mem = ship = None
                        continue
                    if weapons.root is None and t >= find_at:
                        find_at = t + 10.0
                        say("Found the list of shots, " + weapons.how + "." if weapons.find()
                            else "The list of shots was not found; trying again in 10 s.")
                        how = weapons.how or how
                        continue
                    entries = weapons.read()
                    if state is None or entries is None:
                        continue
                    shield = struct.unpack("<f", mem.read(ship.address + ship.id_at + SHIELD, 4))[0]
                    life = state.hp + (shield if math.isfinite(shield) and 0 <= shield < 1e7 else 0.0)
                    weapons.learn(entries)
                    study.add(t, state, ship.address, life, entries, mem.read(ship.address, SHIP),
                              weapons.target())
                except GameError as e:
                    if str(e) != said:
                        said = str(e)
                        say(said)
                    read_at = t + 1.0
                line = study.now_text(t)
                if t - said_at >= (2.0 if line.startswith("No") else 0.5):
                    said_at = t
                    say(line)
                if t - saved_at >= 5:
                    saved_at = t
                    save(study.report(how, weapons, counters=False))
            sleep(0.005)
        return how
    finally:
        save(study.report(how, weapons))
        if mem:
            mem.close()


def saved_id():
    try:
        folder = Path(os.environ["APPDATA"]) / "AceTrainer"
        return int(json.loads((folder / "settings.json").read_text("utf-8"))["id"]) or None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--id", type=int, default=saved_id(), help="character ID; usually taken from AceTrainer")
    args = ap.parse_args()
    if sys.platform != "win32":
        sys.exit("Run this on the Windows PC where the game is.")
    if not args.id:
        sys.exit("Add your character ID:  python spike/missile.py --id 12345")
    study, file, thaw = Study(), Path("missile_report.txt").resolve(), no_freezing()
    print("Watching only, it presses nothing. F10 ends it.")
    try:
        watch(args.id, study, f10(), save=lambda text: file.write_text(text, "utf-8"))
    except KeyboardInterrupt:
        pass
    finally:
        thaw()
    print("\n" + file.read_text("utf-8").split("\nraw entries:")[0])
    print(f"\nSaved as {file}\nPlease send that whole file.")


if __name__ == "__main__":
    main()
