# macOS numbers, not Windows results

These numbers are from the demo on a Mac. They compare changes. They do **not** prove the Windows budget in
`CLAUDE.md`.

- Machine: Apple M3, 16 GB, macOS 26.6 (Apple silicon).
- Date: 2026-12-30. Rust 1.101.0. Commit: the one that holds this file (`git log -1 docs/rust/measurements.md`);
  the demo code is the same as at that commit.
- Build: `cargo build --release -p acetrainer-app --bin demo` (software renderer, `opt-level = "z"`, stripped).
- The demo opens two windows: the app and a small strip of demo buttons (`DemoBar`). Both are in every number.
  The real app has no strip.

## Commands

States are set with `demo --state <main|mini|fly|fly-mini>`. It sets the state and stays there. `fly` presses
Start in the main view, `fly-mini` presses Start in mini mode. The flight is the simulated one (`SimEngine`).

    target/release/demo --state <state> &          # PID is printed on the "state ... is set" line
    # wait 3 s, then twice, 30 s apart:  ps -o time= -p <PID>        (CPU time of the process)
    ps -o rss= -p <PID>                            # RSS
    footprint -p <PID>                             # phys_footprint
    vmmap -summary <PID>                           # where the memory is
    kill <PID>

    target/release/demo --idle 10                  # the four pages, CPU time in 10 idle seconds each

## Results

| State | CPU in 30 s | RSS | Physical footprint |
| --- | --- | --- | --- |
| Main window, idle | 0.00 s (0%) | 117 MB | 49 MB |
| Mini mode, idle | 0.00 s (0%) | 120 MB | 53 MB |
| Flying, main view | 0.29 s (about 1%) | 118 MB | 50 MB |
| Flying, mini mode | 0.03 s (about 0.1%) | 122 MB | 54 MB |

Pages idle (`demo --idle 10`): Routes, Trips, Camera, Settings: 0.00 s of CPU in 10 s each.

Release `demo` binary on macOS: 9,101,456 bytes (8.7 MB). Linked Windows `demo.exe` (`scripts/windows.sh build`,
gnu target): 10,631,680 bytes (10.1 MB), see `docs/rust/windows-build.md`.

The two memory columns are different things. **RSS** counts every page the process maps, shared system libraries
included. **Physical footprint** (from `footprint`, equal to `vmmap -summary` "Physical footprint") is the memory
that belongs to this process; use it, not RSS. The CPU figure has a resolution of 10 ms; "about 1%" is 0.29 s over 30 s.
Each number is one run of 30 s, not an average.

## Where the memory goes (`vmmap -summary`, main window idle)

The footprint is far above 20 MB. Nothing was tuned. As far as `vmmap` shows:
- `MALLOC_LARGE` about 9 MB dirty, plus about 14.5 MB freed but still held: large buffers. They are most likely
  the pixel buffers of the software renderer (two windows) and the PNG/image data.
- `MALLOC_SMALL` about 10 MB: ordinary heap (Slint component trees, models, strings).
- `CoreAnimation` about 9 MB: macOS window surfaces. This part is macOS only; on Windows the window is a plain
  bitmap copy and this line does not exist.
- Stacks and the rest are under 1 MB.

## What this does not prove

- **The Windows targets are not proven**: RAM under 20 MB, CPU idle under 1%, CPU in flight under 2%, `.exe`
  under 10 MB. The app has **no closed-window (tray) state yet**, and the budget is defined for the window closed
  with the game running. All rows above have a window open. There is no real engine either, so no memory reading,
  input, overlay or hotkey cost is in any number.
- The `.exe` is 10.1 MB, a little above the 10 MB target (the demo, with its strip and the simulated engine). It is
  linked with Zig and never run.
- Worth watching on Windows: the footprint of the window buffers when the window is open and when it is closed
  (the buffers should be freed on close); the zoom loop (4 ms while the angle is held); the overlay poll; the
  `.exe` size once the engine is in.
- Idle CPU is 0 because nothing redraws and no timer runs while nothing changes (`Publisher`). A flight redraws on
  each new snapshot.
