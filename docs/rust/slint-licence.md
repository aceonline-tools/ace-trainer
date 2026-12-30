# Slint licence

Checked on 2026-12-30 against Slint 1.19.1 (the version used here; crates.io says
`GPL-3.0-only OR LicenseRef-Slint-Royalty-free-2.0 OR LicenseRef-Slint-Software-3.0`) and the
repository's `master` (which already names Commercial 4.0). This is a reading of the published
terms, not legal advice. Re-check before the first release.

Sources:
- <https://github.com/slint-ui/slint/blob/master/LICENSE.md>
- <https://github.com/slint-ui/slint/blob/master/LICENSES/LicenseRef-Slint-Royalty-free-2.0.md> (version 2.0)
- <https://github.com/slint-ui/slint/blob/master/FAQ.md#licensing>
- <https://slint.dev/pricing> (the old `slint.dev/terms-and-conditions` now only points to `slint.dev/legal`; I could not read that page, so the terms above come from the repository)

## The options (pick any one)

1. **Royalty-free 2.0.** Free. Allowed for proprietary desktop, mobile and web applications. Not for embedded systems.
2. **GPL-3.0-only.** Free. Allowed for open source software under GPL-compatible terms, any platform. The whole
   combined program is then GPL-3 when it is given to others (our own files may stay MIT or Apache-2.0).
3. **Commercial.** Paid, see the pricing page. Proprietary, including embedded; our own terms.

## What this project relies on

**Royalty-free 2.0.** AceTrainer is a desktop application on the user's own Windows PC, installed as one
application among many. That is the "Desktop Application" the licence names. It is not an embedded system.

- **Only for ourselves, never given to others:** the Royalty-free attribution is aimed at distribution, so nothing
  is owed in practice. Keep to the other limits anyway.
- **Given to others (a download, a shared file):** it is distribution, so the attribution condition applies.
- GPL is the other free route if the source is published under GPL-3. Not chosen, because it forces GPL on the whole program.

## What Royalty-free requires in practice

When the app is distributed, do one of these:

- (a) Show the `AboutSlint` widget in an "About" screen or dialog reachable from the top level menu. With no
  such screen, show it on the splash screen. **Needs to be built into the real UI (T4/T5); the demo has none.**
- (b) Show the Slint attribution badge (`MadeWithSlint-logo-whitebg.png` in the Slint repository, `logo/`) on a
  public web page, best where the binaries are downloaded, easy to find.

Also:
- Do not distribute Slint alone, without an application around it.
- Do not use it in an embedded system.
- Do not distribute an application that exposes Slint's APIs, in part or in total.
- Do not remove or change licence notices in Slint's source.

## Other licences in the dependency tree

`cargo tree` shows many other crates (winit, softbuffer, fonts, ...) under MIT, Apache-2.0, and similar. Their
notices should go into a third-party notice file when the app is first shipped (for example with `cargo-about`).
Not done in T1.
