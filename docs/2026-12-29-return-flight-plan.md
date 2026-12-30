# Return flight, steps 1 and 2: record a route and fly it back

**Goal:** record the way from the respawn place to the training spot, and fly it back on a button press.
**Spec:** `2026-12-29-return-flight-design.md`. Approved by the user on 2026-12-29 ("ok"), to be built in this session.
**Tech:** Python 3.9+, PySide6 for the window, standard library otherwise. No git repository here, so no commits.

## Constraints

- Never write to the game's memory. Stop if a known anti-cheat service runs. No hiding, no workarounds.
- Mouse and keys only while the game window is in front; F10 always stops.
- Every way of stopping releases all keys and buttons.

## Files

| File | Job | Main names |
|---|---|---|
| `acetrainer/game.py` | find and read the ship | `State`, `Ship.read() -> State or None`, `connect(ident)`, `GameError` |
| `acetrainer/pad.py` | mouse, keys, hotkeys | `Pad.cursor/key/release/in_front/cursor_moved/hotkeys` |
| `acetrainer/route.py` | points, recording, files | `Route.project(pos, since)`, `Route.at(way)`, `Recorder.add(state)`, `Store` |
| `acetrainer/pilot.py` | where to put the cursor | `Pilot.steer(direction, up, wanted) -> Command` |
| `acetrainer/flight.py` | one flight, step by step | `Flight.step(state, now)`, `Stopped(reason)` |
| `acetrainer/worker.py` | background loop, hotkeys | `Worker.record/fly/stop`, `Worker.status` |
| `acetrainer/window.py`, `run.py` | the window | |
| `tests/fake.py` | a game that turns like the real one | `FakeGame` |

## Tasks (test first, each ends with its tests passing)

- [x] Route: recording, saving, nearest point, progress along the route
- [x] Pilot and flight against the fake game
- [x] Game reading and input, moved over from the spike
- [x] Worker, then the window

## Changes from the design, decided while planning

- Leftover turn: instead of subtracting a measured rate, the cursor first goes just past the centre on the *old*
  side for one step. The game then cuts the leftover to almost nothing.
- "No progress for 6 seconds" becomes: moved under 100 units in 3 seconds (blocked), or 12 seconds without getting
  further along the route or closer to it. Turning round after joining can take more than 6 seconds.
- After the user's request: no limit on the distance from the route, and mouse or keys on the way do not stop it.
- Hotkeys, so the game can stay in front: F8 record, F9 fly, F10 stop.

- Routes have no spot name. Routes on one map that end within 500 units of the chosen one lead to the same spot, and
  the nearest of them is flown.
- F10 also turns "Return after death" off, and it is off each time the app starts.

## Review focus (each has a test)

- The route passes close to itself: progress must not jump to the later part.
- The ship starts facing away from the route, or upside down.
- Another gear or engine that turns half as fast, or faster, than the measured one.
- Slow or uneven steps when the PC is busy.
- A damaged or half-written route file must not stop the app from starting.
