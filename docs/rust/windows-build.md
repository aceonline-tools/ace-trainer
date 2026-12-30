# Windows x64 from macOS (Apple silicon)

Everything is user-level: no Homebrew, no sudo, no Microsoft files, no licence accepted.

## Type-check: works

    scripts/windows.sh

Runs `cargo check --workspace --all-targets --target x86_64-pc-windows-msvc`. Needs only rustup's Rust target
(`rust-toolchain.toml` installs it). Result on 2026-12-30: finished with no errors or warnings.

## Linked .exe

    scripts/windows.sh build

Builds `target/x86_64-pc-windows-gnu/release/demo.exe` with `cargo zigbuild`, which uses Zig as the C compiler
and linker (Zig carries its own mingw headers and import libraries). The owner allowed this: user-level only, no
system or Homebrew install, no Microsoft SDK terms. If Zig or cargo-zigbuild is missing, the script says what to
install. One-time setup:

    rustup target add x86_64-pc-windows-gnu        # also in rust-toolchain.toml
    cargo install cargo-zigbuild                   # 0.25.1 used

Zig 0.17.1 for aarch64 macOS:
- Source: https://ziglang.org/download/ (`https://ziglang.org/download/0.17.1/zig-aarch64-macos-0.17.1.tar.xz`)
- sha256: `75f1bc7a1e9852f17ec9a0c1895f767c4ec56d46bc8a834920eece1d0359dd8d` (check it: `shasum -a 256 <file>`)
- Unpack so that `~/.local/zig/zig-aarch64-macos-0.17.1/zig` exists.

To remove it: `rm -rf ~/.local/zig` (Zig only), and `cargo uninstall cargo-zigbuild` (the cargo helper).

Result on 2026-12-30: `PE32+ executable (console) x86-64, for MS Windows`, 10.1 MB, 10,631,680 bytes (`strip` on, `opt-level = "z"`; it was 7.5 MB before the full UI). That is above the 10 MB target for the product `.exe`.
**Only linked, in one trial run. It has not been run on Windows**, so nothing is claimed about it working there.

Limits of this route:
- It is the **gnu** ABI (mingw), not **msvc**. Fine for a demo; for a release decide whether msvc is wanted
  (memory-reading and input code for Windows will use the `windows`/`windows-sys` crates, which work with both).
- It is a console-subsystem binary: a console window opens beside the UI. The product binary needs
  `#![windows_subsystem = "windows"]`.
- Not tried: msvc linking with `cargo-xwin` or `xwin`. They download the Microsoft CRT and Windows SDK, which
  needs acceptance of Microsoft's licence. That is the owner's call, so it was not done. Option if wanted:
  `cargo install cargo-xwin`, then `cargo xwin build --target x86_64-pc-windows-msvc` (it asks for the licence).

## Still missing for a trustworthy Windows result

- A Windows machine or VM to run the .exe: window, software renderer, Vietnamese font (Segoe UI), DPI.
- The real engine (memory reading, input, overlay) is not written; it comes later behind `cfg(windows)`.
