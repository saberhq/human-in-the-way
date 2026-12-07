# Changelog

## 0.1.0 · 2026-12-07

The first release.

- `SETUP.md`: the interview a person's own agent follows to add up to seven pieces, one question at a time, only adding.
- Templates for the four pieces that are plain files: the rules block, tasks (each with a parent and a type from the
  list setup asks for) and hand-offs, ideas and reading notes, and two repositories with a guard on public commits.
- A Claude Code plugin for the other three: a hook that files the three lines in a local ledger of questions; the tool
  `hitw`, which keeps blocks of task ids for a task's parts too; a dashboard with four views (Geist fonts under the SIL
  Open Font License), whose Docs view marks each task, question, idea, file or session a file names; four helper roles;
  five slash commands, `/away` among them. The dashboard's answers carry a mark with a key kept on the machine.
- `hitw settings` and the dashboard's gear set its title and its colour, one of six (carmine by default), and show the
  kit's version and three choices of each machine, off until typed: a fixed address (always on through a login service
  on macOS), a sign-in kept up to 30 days, and each session's detail, read from Claude Code's files into memory only.
- No update check, no host reached, no telemetry; Python 3.9 or later, standard library only. `tools/coldstart/` has
  real sessions set a made-up project up (by hand); `tools/make_demo.py` lays down the demo with made-up conversations.
