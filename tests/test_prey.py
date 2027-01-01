"""Which mob to shoot: in a small world that locks on, turns and counts damage as it was measured in the real game."""
import math
import unittest

from acetrainer import prey
from acetrainer.farm import PET, SIEGE, Farm, Gear, Plan, Target, Weapon
from acetrainer.game import CAMERA_NAME, CAMERA_SLOT, LANDED, GameError, State
from acetrainer.prey import Field, Hunt, turned
from acetrainer.threats import SCENE_NAME, SCENE_SLOT
from tests.test_farm import SLOTS
from tests.test_shop import City

FRAME, LIFE, HIT, REACH = 1 / 64, 22000, 338, 2150


class World:
    """The field and the pad at once. The gear stands at 0, 0, 0 and looks to +z."""

    def __init__(self, **mobs):
        self.alive, self.t, self.heading, self.x, self.lock, self.ammo = {}, 0.0, 0.0, 0.0, 0, 100_000
        self.names, self.covered, self.down, self.shifts = {}, set(), set(), 0
        self.got, self.taken, self.late, self.fires, self.others, self.owns = [], [], 0.0, True, {}, {}
        self.broken = False
        for name, (degrees, far, *hp) in mobs.items():
            self.add(name, degrees, far, *hp)

    def add(self, name, degrees, far, hp=LIFE, most=LIFE):
        which = self.names.setdefault(name, len(self.names) + 1)
        a = math.radians(degrees)
        self.alive[which] = [hp, most, (far * math.sin(a), 0.0, far * math.cos(a))]
        self.owns[which] = 0
        return which

    # the field
    def here(self):
        return 0.0, 0.0, 0.0

    def locked(self):
        if self.broken:
            raise GameError("no")
        return self.lock

    def hp(self, which):
        return self.alive[which][0]

    def mobs(self):
        return {which: tuple(mob) for which, mob in self.alive.items()}

    def view(self):
        return self.heading, 0.0

    def shots(self, i):
        return self.ammo

    def reach(self, i):
        return REACH

    # the pad
    def cursor(self, x, y):
        self.x = x

    def button(self, name, on):
        (self.down.add if on else self.down.discard)(name)

    def tap(self, key):
        self.shifts += key == prey.SHIFT
        self.lock = 0                       # with the cursor in the middle the game takes the nearest one again

    # the game
    def frame(self, fires):
        self.t += FRAME
        living = {which: mob for which, mob in self.alive.items() if mob[0] > 0}
        if self.lock and self.lock not in living:
            self.lock = 0
        if not self.lock and abs(self.x) <= 0.06:
            s, c = math.sin(math.radians(self.heading)), math.cos(math.radians(self.heading))
            front = [(math.hypot(x, z), which) for which, (_, _, (x, _, z)) in living.items() if x * s + z * c > 0]
            self.lock = min(front, default=(0, 0))[1]
        if self.lock:
            x, _, z = living[self.lock][2]
            off = turned(math.degrees(math.atan2(x, z)) - self.heading)
            self.heading += math.copysign(min(abs(off), 300 * FRAME), off)
        elif abs(self.x) > 0.06:
            self.heading = turned(self.heading + math.copysign({0.1: 45, 0.2: 120, 0.4: 230, 0.8: 300}[abs(self.x)] * FRAME, self.x))
        if fires and self.lock:
            self.late += FRAME * 28
            while self.late >= 1:
                self.late -= 1
                self.ammo -= 1
                if self.lock not in self.covered and math.dist(living[self.lock][2], self.here()) < REACH:
                    self.hurt(self.lock, HIT, True)
        if int(self.t / 0.15) != int((self.t - FRAME) / 0.15):          # the others hit in lumps, as players do
            for which, per_second in self.others.items():
                if which in living:
                    self.hurt(which, per_second * 0.15, False)

    def hurt(self, which, damage, own):
        mob = self.alive[which]
        if mob[0] > 0:
            self.owns[which] += min(damage, mob[0]) * own
            mob[0] = max(0, int(mob[0] - damage))
            if not mob[0]:
                name = next(n for n, w in self.names.items() if w == which)
                (self.got if self.owns[which] * 2 > mob[1] else self.taken).append(name)

    def run(self, hunt, seconds, until=lambda: False):
        end = self.t + seconds
        while self.t < end and not until():
            busy = hunt.step(self, 0, self, self.t)
            if busy and self.down:
                raise AssertionError("fires while it turns")
            if not busy:
                self.button("left", True)
            self.frame(not busy)
        return self


class HuntTest(unittest.TestCase):
    def test_leaves_a_mob_that_no_shot_hurts(self):
        world, hunt = World(hidden=(0, 400), free=(120, 900)), Hunt()
        world.covered.add(1)
        world.run(hunt, 6, until=lambda: world.got)
        self.assertEqual(world.got, ["free"])
        self.assertLess(world.t, 4)
        self.assertEqual(hunt.why, {"not hurt": 1})
        world.run(hunt, 0.1)
        world.add("free", 130, 900)             # the hidden one stands still, so it is left alone for long
        world.lock = 1
        before, world.got = world.t, []
        world.run(hunt, 6, until=lambda: world.got)
        self.assertLess(world.t - before, 3.2)
        world.run(hunt, 0.1)
        self.assertEqual((hunt.won, hunt.lost), (2, 0))

    def test_without_it_the_hidden_one_is_kept_for_good(self):
        world = World(hidden=(0, 400), free=(120, 900))         # so the test above shows something
        world.covered.add(1)
        for _ in range(64 * 20):
            world.frame(True)
        self.assertEqual((world.got, world.lock), ([], 1))

    def test_fires_on_if_nothing_else_is_around(self):
        world, hunt = World(hidden=(0, 400), far=(90, 3000)), Hunt()
        world.covered.add(1)
        world.run(hunt, 10)
        self.assertEqual((hunt.turns, world.shifts, world.lock), (0, 0, 1))

    def test_too_far(self):
        world, hunt = World(far=(0, 2600), near=(170, 1500)), Hunt()
        world.run(hunt, 5, until=lambda: world.got)
        self.assertEqual((world.got, hunt.why), (["near"], {"too far": 1}))
        self.assertGreater(world.alive[1][0], LIFE - 1)

    def test_turns_where_nothing_is_in_front(self):
        world, hunt = World(behind=(180, 700)), Hunt()
        world.run(hunt, 5, until=lambda: world.got)
        self.assertEqual((world.got, hunt.why), (["behind"], {"none": 1}))

    def test_leaves_what_others_have_won(self):
        world, hunt = World(theirs=(0, 500, 9000), fresh=(100, 800)), Hunt()
        world.run(hunt, 5, until=lambda: world.got)
        self.assertEqual((world.got, hunt.why, world.owns[1]), (["fresh"], {"lost": 1}, 0))

    def test_takes_what_can_still_be_won(self):
        world, hunt = World(hurt=(0, 500, 14000), fresh=(100, 800)), Hunt()
        world.run(hunt, 5, until=lambda: world.got)
        self.assertEqual((world.got, hunt.turns), (["hurt"], 0))

    def test_leaves_a_won_one_to_the_others(self):
        world, hunt = World(a=(0, 500), b=(20, 800), c=(-20, 900)), Hunt()
        world.run(hunt, 9, until=lambda: len(world.got) == 3)   # first it learns what a shot does
        for name, degrees, far in ("a", 0, 500), ("b", 100, 800):
            world.add(name, degrees, far)
        world.got, world.lock, world.others = [], 1, {1: 2500}
        world.run(hunt, 8, until=lambda: len(world.got) == 2)
        self.assertEqual((sorted(world.got), world.taken), (["a", "b"], []))
        self.assertEqual(hunt.why, {"won": 1})
        world.run(hunt, 0.1)
        self.assertEqual((hunt.won, hunt.lost), (5, 0))
        self.assertLess(world.owns[1], 0.75 * LIFE)
        self.assertAlmostEqual(hunt.mobs[1].own, world.owns[1], delta=1500)

    def test_does_not_turn_away_from_what_is_as_good_as_dead(self):
        for left, turns in (2500, 0), (9000, 1):
            world, hunt = World(theirs=(0, 500, left), fresh=(100, 800)), Hunt()
            world.run(hunt, 0.2)
            self.assertEqual(hunt.turns, turns)

    def test_finishes_a_won_one_that_nobody_else_fires_at(self):
        world, hunt = World(a=(0, 500), b=(100, 800)), Hunt()
        world.run(hunt, 8, until=lambda: len(world.got) == 2)
        self.assertEqual((world.got, hunt.turns <= 1), (["a", "b"], True))

    def test_not_stealing(self):
        for steal in (True, False):
            world, hunt = World(theirs=(0, 500, 19000), fresh=(100, 800)), Hunt(steal)
            world.others = {1: 2000}
            world.run(hunt, 1.0)
            self.assertEqual(hunt.why, {} if steal else {"theirs": 1})

    def test_lost_ones_are_counted(self):
        world, hunt = World(theirs=(0, 500)), Hunt()
        world.others, hunt.hit = {1: 20000}, HIT
        world.run(hunt, 3, until=lambda: world.taken)
        world.run(hunt, 0.1)
        self.assertEqual((world.taken, hunt.won, hunt.lost), (["theirs"], 0, 1))

    def test_nearly_dead_is_not_hidden(self):
        world, hunt = World(weak=(0, 500, 12000), other=(100, 900)), Hunt()
        hunt.per_shot.extend([HIT] * 3)
        hunt.hit = HIT
        world.run(hunt, 4, until=lambda: len(world.got) == 1)
        self.assertEqual((world.got, hunt.turns), (["weak"], 0))

    def test_a_giant_is_left(self):
        world, hunt = World(giant=(0, 300, 6_900_000, 6_900_000), small=(90, 900)), Hunt()
        world.run(hunt, 5, until=lambda: world.got)
        self.assertEqual((world.got, hunt.why), (["small"], {"too big": 1}))

    def test_a_crowd_with_hidden_ones(self):
        """The north of the spot is hidden, as on the real map. With the choice, far more are killed."""
        killed = []
        for choose in (False, True):
            world, hunt = World(), Hunt()
            for i, far in enumerate((470, 620, 765, 855)):
                world.covered.add(world.add(f"hidden{i}", 10 * i, far))
            for i in range(8):
                world.add(f"free{i}", 60 + 30 * i, 900 + 100 * i)
            for _ in range(60):
                for _ in range(64):
                    world.frame(not (choose and hunt.step(world, 0, world, world.t)))
                for i in range(8):
                    if world.alive[world.names[f"free{i}"]][0] <= 0:
                        world.add(f"free{i}", 60 + 30 * i, 900 + 100 * i)
            killed.append(len(world.got))
        self.assertGreater(killed[1], 18)
        self.assertGreater(killed[1], 1.5 * killed[0])

    def test_learns_the_damage(self):
        world, hunt = World(**{f"m{i}": (10 * i, 600 + i) for i in range(6)}), Hunt()
        world.run(hunt, 9)
        self.assertAlmostEqual(hunt.hit, HIT, delta=25)
        self.assertAlmostEqual(hunt.rate, HIT * 28, delta=1500)

    def test_pause(self):
        world, hunt = World(far=(0, 2600), near=(170, 1500)), Hunt()
        world.run(hunt, 2, until=lambda: hunt.turn)
        self.assertTrue(hunt.turn)
        hunt.pause()
        world.cursor(0, 0)
        world.run(hunt, 6, until=lambda: world.got)
        self.assertEqual(world.got, ["near"])


class WithFarm(World):
    """As much of the game as Farm needs: it stands on the ground with the siege skill on, and the left weapon fires."""

    def __init__(self, **mobs):
        super().__init__(**mobs)
        self.front, self.hp_left, self.fired_aside, self.most_down = True, 1000.0, 0, set()

    def in_front(self):
        return self.front

    def release(self):
        self.down.clear()

    @property
    def buttons(self):
        return self.down

    def cursor(self, x, y):
        if not self.front:
            raise GameError("The game window is not in front.")
        self.x = x

    hold = leave = beep = lambda self, *_: None

    def state(self):
        return State((0, 0, 0), (0, 0, 1), (0, 1, 0), self.hp_left, 900, 3003, LANDED, 1200.0)

    def gear(self):
        weapon = Weapon("Rantea", self.ammo, 1)
        target = Target(self.lock, self.alive[self.lock][0], math.dist(self.alive[self.lock][2], self.here())) if self.lock else None
        return Gear((weapon, None), frozenset({SIEGE}), SLOTS, 0, on_ground=True, target=target, pet=frozenset(PET))

    def play(self, farm, seconds, until=lambda: False):
        end, step_at, said = self.t + seconds, 0.0, ""
        while self.t < end and not until():
            if self.t >= step_at:
                said, step_at = farm.step(self.state(), self.gear(), 3, self, self.t), self.t + 0.05
            farm.pull(lambda i: None, self, self.t)
            self.fired_aside += bool(self.down) and abs(self.x) > 0.06
            self.frame("left" in self.down)
        return said


class FarmTest(unittest.TestCase):
    def rig(self, field=True, steal=True, **mobs):
        world = WithFarm(**mobs)
        return world, Farm(Plan(steal=steal), 0.0, lambda text: None, field=lambda: world if field else None)

    def test_chooses(self):
        world, farm = self.rig(hidden=(0, 400), free=(120, 900))
        world.covered.add(1)
        said = world.play(farm, 9)
        self.assertEqual((world.got, world.fired_aside, farm.hunt.why["not hurt"]), (["free"], 0, 1))
        self.assertIn("1 mob won.", said)

    def test_lets_go_of_the_pad(self):
        for what in "front", "hp_left":
            world, farm = self.rig(far=(0, 2600), near=(170, 1500))
            world.play(farm, 5, until=lambda: farm.hunt.turn)
            self.assertTrue(farm.hunt.turn)
            setattr(world, what, 0)
            said = farm.step(world.state(), world.gear(), 3, world, world.t)
            self.assertEqual((farm.hunt.turn, world.down), (None, set()))
            self.assertIn(said, ("Click into the game.", "The gear died."))

    def test_shift_alone_if_the_field_cannot_be_read(self):
        for broken in False, True:
            world, farm = self.rig(field=broken, hidden=(0, 400), free=(120, 900))
            world.broken = broken
            world.covered.add(1)
            world.play(farm, 6)
            self.assertEqual((farm.hunting, farm.hunt.turns), (False, 0))
            self.assertGreater(world.shifts, 0)
            self.assertLess(world.ammo, 100_000 - 1.8 * 28)     # it goes on firing
            world.broken = False
            if broken:
                world.play(farm, 9, until=lambda: world.got)
                self.assertEqual((world.got, farm.hunting), (["free"], True))

    def test_the_tick_box(self):
        self.assertEqual([self.rig(steal=steal)[1].hunt.steal for steal in (True, False)], [True, False])


class FieldTest(unittest.TestCase):
    def client(self):
        mem = City()
        for i, name in enumerate((SCENE_NAME, CAMERA_NAME, prey.MOB)):
            if name not in mem.vt:
                mem.vt[name] = mem._class(name, 0xB000 + 0x400 * i)
        scene, camera, ship = mem.object(SCENE_NAME, 512), mem.object(CAMERA_NAME, 512), mem.room(0x2000)
        mem.slots[SCENE_SLOT], mem.slots[CAMERA_SLOT] = scene, camera
        mem.mob, head, node = mem.object(prey.MOB, 3304), mem.room(64), mem.room(64)
        mem.put(mem.mob + 48, "<3f", 300, 20, -400)
        mem.put(mem.mob + 3172, "<i", 12000)
        mem.put(mem.mob + 3216, "<i", 22000)
        mem.put(head, "<3QH", node, node, node, 0x101)
        mem.put(node, "<3QHxxxxxxQQ", head, head, head, 1, 5, mem.mob)
        mem.put(scene + 192, "<2Q", head, 1)
        mem.camera = camera
        self.look(mem, 90)
        weapon, item, info = mem.room(160), mem.room(128), mem.room(128)
        mem.put(ship + 7464, "<Q", weapon)
        mem.put(weapon + 80, "<Q", item)
        mem.put(item + 32, "<Q", info)
        mem.put(item + 64, "<i", 5432)
        mem.put(info + 106, "<H", 1100)
        mem.put(ship + 3768, "<Q", mem.mob)
        mem.put(ship + 48, "<3f", 1, 2, 3)
        mem.ship = ship
        return mem

    def look(self, mem, degrees, length=1.0):
        a = math.radians(degrees)
        mem.put(mem.camera + 80, "<16f", *(0, 0, math.sin(a) * length, 0) + (0, 0, 0, 0) + (0, 0, math.cos(a) * length, 0) + (0, 0, 0, 1))

    def test_reads_it(self):
        mem = self.client()
        field = Field(mem, mem.ship)
        self.assertEqual(field.mobs(), {mem.mob: (12000, 22000, (300, 20, -400))})
        self.assertEqual((field.locked(), field.hp(mem.mob), field.shots(0), field.shots(1)), (mem.mob, 12000, 5432, 0))
        self.assertAlmostEqual(field.view()[0], 90, places=3)
        self.assertEqual(field.here(), (1, 2, 3))
        self.assertAlmostEqual(field.reach(0), 2145)
        self.assertEqual(field.reach(1), math.inf)

    def test_refuses_what_it_does_not_know(self):
        mem = self.client()
        self.look(mem, 90, 7)
        with self.assertRaises(GameError):
            Field(mem, mem.ship)
        mem = self.client()
        mem.put(mem.mob, "<Q", 0)
        with self.assertRaises(GameError):
            Field(mem, mem.ship)


if __name__ == "__main__":
    unittest.main()
