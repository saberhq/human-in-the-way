# Two repositories

## What it is for

A project you publish holds two kinds of text: what the code does, and why (plans, tasks, ideas that failed, the
reasons behind each decision). One `git add` of the wrong folder publishes the why, and once it is pushed, taking
it back means rewriting public history. This piece keeps the why in a private repository, a folder inside the
public one that the public one ignores.

## What it adds

Setup asks this only where there is git and you publish the project, or plan to.

- A `two-repos` block in `.gitignore` that ignores the private folder (by default `private/`).
- The guard, `.git/hooks/pre-commit`: it refuses a commit that adds or changes any path under the private folder,
  and says so in one line. Setup writes nothing into `.git/`: it shows you two lines to run that place the guard, or,
  when git has `core.hooksPath` set or a `pre-commit` hook is there, the guard's lines to add to yours, above its
  first `exit`: lines placed after an `exit` never run. Once you say it is in place, setup checks the file and
  records it; when you come back, it looks again that the lines come before any `exit`.
- `private/README.md`, which says what lives there and what the guard is not.
- The tasks, hand-offs and ideas folders go inside the private folder (`private/tasks/` …). The records folder,
  `.ledger/`, stays at the project's root.
- Rule 15 in the rules block: "public text says what the code does, and the why stays private".

Making the private folder a repository of its own (`git init` inside it) is yours: setup shows the command. Push it to a private remote of its own; nothing in the public repository keeps a copy.

## A day with it

Your project on street trees and summer heat is public, with its code and its maps. A session writes why the
canopy threshold failed into `private/ideas/canopy-threshold.md`, and the public `README.md` says only what the
code computes. Later another session stages a file from `private/` into a public commit by mistake. The guard
refuses the commit with one line naming the private folder, and nothing reaches the public history.

## What it cannot do

- The guard lives in one clone. A new clone of the public repository has no guard until it is added again.
- One flag skips it: `git commit --no-verify`.
- When git reads its hooks from another folder (`core.hooksPath`), the guard runs only if you added its lines there.
- It checks paths, not words. Text copied from a private file into a public one passes.
- It does not back the private repository up: that repository's remote is yours to set.

## How to remove it

Ask a session to remove the two repositories piece. The private repository, its files and its history stay where
they are. The guard and the private folder's `README.md` go only while each is byte for byte the kit's template, filled in
for this project; other clones never had the guard. Rule 15 leaves the rules block when the session writes the block again. Without
the block in `.gitignore`, the private folder shows as untracked again, so one careless `git add` could commit it.
