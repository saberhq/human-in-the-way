# The private repository

This folder is a git repository of its own, kept private, checked out inside the public one. The
public repository ignores it: see the marked block in its `.gitignore`.

## What lives here

- The why: plans, tasks, hand-offs, ideas, reading notes, and the reason behind each decision.
- The public repository holds the what: the code, the tests, the configs, and text that says what
  the code does.

When unsure where a file goes, it goes here. Moving a file to the public side later is one commit;
taking it back would mean rewriting public history. Push this repository to a private remote of its
own: nothing in the public repository keeps a copy of it.

## The guard

The public repository's `.git/hooks/pre-commit` refuses a commit that holds any path under this
folder, and says so in one line. What the guard is not:
- It lives in one clone. A new clone of the public repository has no guard until it is added again.
- One flag skips it: `git commit --no-verify`.
- When git is set to read its hooks from another folder (`core.hooksPath`), it runs only if its
  lines were added there, above the first `exit`.
