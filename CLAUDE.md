# AceTrainer, Rust rewrite

Windows x64 companion app for a game client (see `README.md` for what it does for the player). The Python app
(`acetrainer/`, `tests/`, `spike/`, `run.py`) is the proof of concept and the **behaviour reference**. This branch
(`feat/rust-rewrite`) rewrites all of it in Rust with Slint (software renderer). New core features land in Python on
`main`, are merged here (`docs/rust/sync.md`), then ported (`docs/rust/porting-map.md`).

Priorities, in order: lowest RAM and CPU, then a good-looking UI.
Development is on macOS Apple silicon. The product runs on Windows only.

## Crates

| Crate | What | May depend on |
| --- | --- | --- |
| `crates/core` | The contract (`Snapshot`, `Command`, `Engine`, `Publisher`) and the files (settings, routes, city trips). Platform-neutral, no window code, `forbid(unsafe_code)`. | serde, serde_json only |
| `crates/sim` | `SimEngine`: a simulated `Engine` (scenes: idle, flying, missiles, respawn, city trip, ...) so the UI works without the game. | core |
| `crates/app` | The Slint UI (main view with setup, Routes, Trips, Camera, Settings pages, mini mode, report) and its binary `demo`. All UI strings are in `src/strings.rs`. | core, sim, slint, png |

Planned (suggestions, see the porting map): a platform-neutral logic crate (route, pilot, flight, ...) and a
Windows-only engine behind `cfg(windows)`. Rules for them: `core` never depends on another crate; logic never depends
on `app`, `sim` or Windows crates; only the Windows engine uses `unsafe` and Win32. The overlay windows are direct
Win32, not Slint.

## Commands

    scripts/demo.sh                      # opens the demo window (release, software renderer)
    scripts/demo.sh --tour <folder>      # drives the live windows with pointer and key events, checks each step (345 checks,
                                         # about 4 minutes), saves 172 PNGs in <folder> (use shots/, git-ignored), exit 1 on a failed check
    scripts/demo.sh --state fly-mini     # main | mini | fly | fly-mini: sets that state and stays (to measure it)
    scripts/demo.sh --idle 10            # opens each of the four pages and prints the CPU time used in 10 idle seconds
    scripts/check.sh                     # rustfmt check, clippy -D warnings, all tests
    scripts/windows.sh                   # type-check for x86_64-pc-windows-msvc (no linking)
    scripts/windows.sh build             # linked demo.exe for x86_64-pc-windows-gnu through Zig (about 10 MB, never run on Windows)

`scripts/windows.sh build` makes the linked `demo.exe` through Zig and cargo-zigbuild (user-level, allowed by the
owner; the script says what to install if they are missing). It is linked but never run on Windows. Do not install
Zig any other way (no Homebrew, no system install). See `docs/rust/windows-build.md`.

Cargo is found through `scripts/env.sh` (rustup, no shell profile changes). Slint licence: `docs/rust/slint-licence.md`.

## Rules

- **Python files are read-only here.** Never edit `acetrainer/`, `tests/`, `spike/`, `run.py`, `requirements.txt`. They
  must stay equal to `main`'s, so merges stay conflict-free. A Python bug is fixed on `main`, then merged.
- **UI text is Vietnamese and lives in one place**: `crates/app/src/strings.rs`. The `.slint` files hold no user text. The only literals are the product name "AceTrainer" (window titles, header) and the English strip of `DemoBar`, which is a demo tool; Rust code sets every other text from `strings.rs`. Check that every new string shows its accents in a screenshot.
- Code, comments and docs are in simple English, short sentences, like `README.md`. No filler.
- **No async runtime** (no tokio), **no web view**. Threads and channels are enough.
- **Few dependencies.** Each new crate needs a reason (size, RAM, build time). Slint keeps its features off
  except the software renderer (`crates/app/Cargo.toml`). Pin what Slint needs (`=1.19.1`).
- **Redraw only on change.** The UI gets a new `Snapshot` only when the engine's value changed (`Publisher`). No UI
  timers and no animation while idle. A timer is allowed only while something visibly moves, and stops after.
- Files keep the Python shapes (`settings.json`, `route-<ns>.json`, `city-<city>-<ns>.json` in `%APPDATA%\AceTrainer`).
  A Python app and the Rust app must read each other's files.
- Python tests are the specification. Port a module together with the behaviour of the tests named in the map.
- The game is read-only except `zoom.py`'s eight camera numbers. Keep that one writer small and separate.
- Commit with explicit paths (`git add <paths>`), never `git add -A`: other people may work in the same tree.

### Panic policy

`panic = "unwind"` in `Cargo.toml`, on purpose. Held keys are released and the game's camera is put back in the
`Drop` of the guard that owns the keys or the camera; unwinding runs it. Do not switch to `abort` and do not
`std::process::exit` while a guard is alive. It does **not** cover a killed process, an abort (a panic while
unwinding), or a power cut. A camera left changed is repaired by "camera back to normal", as in Python. The real engine should
catch a panic on its thread, end training with the reason, and let the UI show it (not built yet).

## Resource budget (Windows app, main window closed, game running)

| | Limit |
| --- | --- |
| RAM (private working set) | under 20 MB |
| CPU, idle | under 1% |
| CPU, in flight | under 2% |
| `.exe` (release, stripped) | under 10 MB |

These are the targets for the Windows build. **Numbers measured on macOS are not Windows results.** Quote them only as
"macOS, not Windows", and use them for comparing changes, not for claiming the budget. The budget is proven only by a
measurement on a Windows machine (Task Manager / `Get-Process`, a few minutes, same steps each time).

## How work is verified

| Claim | Proof |
| --- | --- |
| Formatting, lints, logic | `scripts/check.sh` passes (it runs `cargo test`). Port a Python test as a Rust test. |
| It compiles for Windows | `scripts/windows.sh` finishes with no errors or warnings. |
| The UI looks and works | `scripts/demo.sh --tour shots`, then **open the PNGs and look at them**: text cut off, accents, contrast, button states. Passing tests do not show this. |
| No redraw or work while idle | A test that counts snapshots / sink calls (see `Publisher`), plus reading the code for timers. |
| "Sao chép báo cáo" with the real clipboard | By hand only: click it, paste into a text editor. The tour never touches the system clipboard (it uses a stand-in and stops without it). |
| Python behaviour is kept | The same case as in the named Python test, in a Rust test. |

Only a Windows machine can prove: that the `.exe` runs, the software renderer and fonts (Segoe UI) with Vietnamese
accents, DPI scaling, memory reading and offsets, input, the overlay above the game, hotkeys, `Drop` cleanup on
a real panic, and every number in the resource budget. Say plainly what was not run on Windows.
The tour on macOS proves the layout of the software renderer only.

## Docs

- `README.md`: what the app does (the player's view). Do not change it.
- `docs/rust/porting-map.md`: every Python module, its Rust place, status, traps. Update it with each port.
- `docs/rust/measurements.md`: macOS numbers (size, memory, CPU), what they do not prove.
- `docs/rust/sync.md`: how to merge `main` here. Holds `Last main commit synced`.
- `docs/rust/windows-build.md`: Windows type-check, linked .exe, Zig source and removal.
- `docs/rust/slint-licence.md`: which Slint licence applies.
- `docs/2026-12-29-*.md`: Python design notes (access card, return flight). Read them before porting those features.
