# Bringing changes over from main

New core features land in Python on `main`. This branch (`feat/rust-rewrite`) merges them, then ports them.
This branch never changes a Python file, so a merge has no conflicts there.

Last main commit synced: 89a1ec7

(Update that line in the merge's follow-up commit, step 7. Nothing else in this file is changed by a sync.)

## Which `main`

Use **`origin/main`**, after `git fetch origin`.

Why: local `main` is the owner's working copy (it is checked out in `/Users/yanmad27/workspace/ace-trainer`, so it
cannot be checked out or pulled from this worktree). It can be behind `origin/main`, or ahead with commits that were
never pushed. `origin/main` is the shared one, and the same for everybody.

At commit `dd91da5` both were at `89a1ec7`. Before every merge, compare them:

    git rev-list --left-right --count main...origin/main

The first number is commits only on local `main`, the second only on `origin/main`. If the first number is above 0,
stop and ask the owner: push them, or say that they should be merged from local `main` instead.

## Steps

All commands run in this worktree, with a clean `git status` (commit or set aside your own work first; do not use
`git stash`, other worktrees share it).

1. **Fetch** (needs the SSH key for `git@github.com`):

       git fetch origin

2. **See what is new** since the last synced commit, only in the parts that matter:

       LAST=$(grep '^Last main commit synced: ' docs/rust/sync.md | awk '{print $NF}')
       git log --oneline --stat $LAST..origin/main -- acetrainer tests docs run.py spike requirements.txt README.md
       git diff $LAST origin/main -- acetrainer tests docs run.py

   Nothing printed: nothing to port. You may still merge to keep up, then do steps 5 to 7.
   Read the new `docs/*.md` (design notes): they say what the feature should do.

3. **Dry run** (changes nothing, prints conflicts if any):

       git merge-tree --write-tree HEAD origin/main && echo clean

   It prints the merged tree id, or the conflicted files and the reason, then `clean` only if there is none.

4. **Merge**:

       git merge --no-ff origin/main -m "Merge main (<short list of what is new>)"

5. **Check that Python files equal main's.** Both commands must print nothing:

       git diff --name-status origin/main -- acetrainer tests spike run.py requirements.txt
       git diff --name-status origin/main -- docs ':!docs/rust'

   A line here means this branch changed a Python file or a main doc. Make those folders equal to main's again
   (this also removes a file main does not have and brings back one it deleted, or the old side of a rename;
   a plain `git checkout origin/main -- <path>` cannot, it fails on a path main lacks):

       git rm -rq --ignore-unmatch -- acetrainer tests spike run.py requirements.txt
       git checkout origin/main -- acetrainer tests spike run.py requirements.txt
       git commit -m "Python files equal main's again"

   If main no longer has a path (a file or a folder: `run.py`, `requirements.txt`, a deleted doc, the old side of
   a rename), it stays removed: leave it out of the `checkout` line, because `checkout` fails on it. To see which
   paths main has, run `git ls-tree -r --name-only origin/main -- <path>`: it prints nothing for a path main no
   longer has. For docs use the same two commands with the file paths the second diff lists, never the whole
   `docs` folder (`docs/rust` is ours). Run the two diffs again: they must print nothing.
   (`README.md` may differ in a way that is main's own, take it as main has it.)

6. **Check the Rust side still builds**: `scripts/check.sh` and `scripts/windows.sh`. A merge does not touch
   `crates/`, so a failure here is not caused by the merge.

7. **Update the map and record the commit**:
   - In `porting-map.md`, for every Python module in the diff of step 2: add or change the row (new module, new
     constant or timing, new behaviour, new or changed test). A changed module whose Rust part exists gets a note
     "Python changed at `<sha>`, Rust not yet updated" until ported. Add new features to the feature table.
   - Set the line `Last main commit synced:` above to `git rev-parse --short origin/main`.
   - Commit with explicit paths: `git add docs/rust/porting-map.md docs/rust/sync.md`, then
     `git commit -m "Sync map to main <sha>" -- docs/rust/porting-map.md docs/rust/sync.md`.

Do not push. Pushing is the owner's decision.

## If there is a conflict

It should not happen in Python files. What this branch changes: `crates/`, `scripts/`, `docs/rust/`, `CLAUDE.md`,
`Cargo.*`, `rust-toolchain.toml`, `rustfmt.toml`, `.gitignore`. A conflict is possible only if `main` touches one of
these (for example `.gitignore`, or a `CLAUDE.md` of its own).

- Python file in conflict: this branch changed it by mistake. Take main's with the two commands of step 5
  (`git rm` then `git checkout`, so a deletion or a rename also comes over; leave out paths main no longer has),
  finish the merge, and find out how the branch changed it (`git log --oneline -- <path>`).
- `.gitignore` or similar: keep both sides' lines.
- `CLAUDE.md` from main: keep this branch's file; put anything useful from main's under a heading at the end.
- Unsure: `git merge --abort` (safe, nothing is lost) and ask the owner.

## What was checked

Steps 2, 3 and 5 and the `rev-list` comparison were run read-only at `dd91da5` against the local `origin/main` ref
(`89a1ec7`): nothing new, merge clean, no differences. Steps 1 (needs network and SSH), 4 and 7 were not run.

At the final milestone commit (2026-12-30, no fetch): local `main` is still `89a1ec7`, so `git log 89a1ec7..main` is
empty. The local `origin/main` ref is **ahead**: `050c765` (farm at the spot with an A-gear, 0.11.0) and `499d726`
(warp shop from memory, 0.9.7) are on it, with 24 Python files changed. They are **not merged and not ported**. Merge
and port them next (the steps above), before treating `Last main commit synced` as current for `origin/main`.
