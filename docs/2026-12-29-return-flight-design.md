# Return flight: design

Status: approved 2026-12-29. Everything here is built, and the player confirmed it on the real game.

## Why

When the gear dies while training, the player presses Esc, reappears on the same map, and flies back to the
training spot by hand. This does that part automatically, so training can go on after a death.

## What it does

1. **Record.** The player flies from the respawn place to the training spot once, with recording on.
2. **Watch.** The app reads HP while the player hunts.
3. **Respawn.** When HP is 0 and the ship state is 3 (fallen), it waits 8 seconds, presses Esc, and waits until HP
   is above 0. This was tested live and worked with one press.
4. **Fly back.** It follows the recorded route with the mouse, and waits at the end.
5. **Hand over.** It beeps. The player hunts; the app goes back to watching.

## What it does not do

- No writes to the game's memory: no teleport, no speed change. It reads memory and uses normal mouse and keys.
- No hiding from, or working around, anti-cheat. If a known anti-cheat service runs, it stops.
- No hunting, looting or repairing. Hunting is the next piece of work.
- No city, gates or map changes. If the gear comes back on another map, it stops.

## Limits the player should know

- The game must stay in front, so the PC cannot be used for anything else while the bot flies.
- Many servers ban bots, whether or not they write to memory. That risk is the player's.

## Approaches

| | Trade-off | |
|---|---|---|
| A. Follow a recorded route | Needs one flight first; follows a path known to be free of mountains | **Chosen by the player** |
| B. Climb, straight line, descend | No recording; can hit mountains | |
| C. Replay recorded mouse moves | Small differences at the start end somewhere else | Dropped |

## How it works

**Measured on the live client, 2026-12-29**

| | |
|---|---|
| Cruising / boost / braking speed | about 288 / 465 / 153 units per second |
| Full sideways / upward turn (cursor at the screen edge) | about 86 / 60 degrees per second |
| Tightest turn at cruising speed | about 190 units radius sideways, 275 upward |
| Respawn place on map 3003 | 9830, 650, 5720; the ship flies forward (towards lower x) by itself straight away |
| One real case | died at 1852, 496, 850: 9348 units away, about 32 seconds at cruising speed |
| Turn build-up | takes about half a second, and what is left stays when the cursor is centred |

**Route.** A point is saved every 100 units, with the map number. A recording that meets the map edge or changes
map is refused. One spot can have several routes, one per respawn place.

**Joining.** After a respawn the app picks the route whose nearest point is closest, however far away that is (the
user asked for no distance limit on 2026-12-29). Until it reaches the route it flies over ground nobody recorded, so
a mountain in between can block it.

**Steering.** 20 times a second: take the route point about 350 units ahead, work out how far the nose is off
sideways and upward as seen from the ship, and place the cursor accordingly. The current turn rate is measured and
subtracted, because the game keeps leftover turn. If the nose is off by more than 25 degrees it brakes with S (60 let slow-turning
gears drift too far in simulated flights). No
boost in the first version.

**Arriving.** Within 200 units of the last point it beeps, holds S and flies a tight circle (about 150 units radius)
until the player moves the mouse. If the player sets a stop key, it presses that instead and stands still.

**It releases everything and stops when**

- F10 is pressed, or the game is no longer in front
- it is blocked (under 100 units in 3 seconds), or for 12 seconds gets neither further along the route nor closer to it
- the gear dies again after 3 returns without 5 minutes of hunting in between (number can be changed)
- it comes back on another map, or the ship cannot be found for 60 seconds after a death
- respawn does not work after 4 presses of Esc

Moving the mouse or pressing keys on the way does not stop it (the user's request, 2026-12-29): the cursor is put back
20 times a second. Only after arriving does moving the mouse mean that the player takes over.

If the gear dies on the way back, that counts as a death and it starts again from respawn.

## The window

```
Character ID    [6165]   Connected. Map 3003, HP 7,245 / 7,245
Route           [Canyon east      v]  [Rename] [Delete]
                10,802 units, about 38 seconds, map 3003
                [x] Return after death, up to [3 times in a row]
[Record route  F8]   [Fly this route  F9]   [Stop  F10]
Status                                         [Copy report]
```

## Parts (builder's calls)

- New app in `AceTrainer/`, Python and PySide6 like Prominence-standalone. It is separate from that app.
- `game.py` finds and reads the ship; `pad.py` mouse and keys; `route.py` record, save, nearest point;
  `pilot.py` steering, no Windows code; `respawn.py` Esc and choosing the route; `worker.py` the steps above; `window.py`. Routes are JSON files.
- The working parts of `spike/fly_test.py` are reused; the spike itself is then deleted.

## Checks

- A fake game that turns like the real one (rates above) flies recorded routes: bends, climbs, a start facing the
  wrong way, joining halfway, being hit off course, and dying on the way.
- Every stop reason has a test that also checks that all keys and buttons are released.
- On the real game: record a short route and return without dying first, then with a real death.

## Open

- The key that stops the ship. Not needed to start: circling is the default.
