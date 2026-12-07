# Installing by hand, day-to-day commands, updating and removing

The [README](../README.md)'s one sentence is the short way in: your agent does the work and tells you what to type.
This page is for looking first, for doing a step yourself, and for taking the kit out again.

## Try the demo first

In a copy of this repository on your machine, run:

    python3 -I tools/make_demo.py <a new folder>

It lays down a made-up project about street trees, the one in the README's picture, and prints one line. That line
opens the demo's dashboard in your browser. Nothing of your own project is touched.

## Two ways to start setup

- **With one sentence, in any agent.** The README's sentence names the kit by its web address. It can name a folder
  instead: clone this repository into a folder outside your project and name that folder. An agent that reads the kit
  on the web asks before it clones it.
- **With the plugin first.** Install it (next section), then say `/setup` in a new session in your project
  (`/human-in-the-way:setup` if another tool already uses `/setup`). It runs the same setup from the installed copy.

Either way your agent first says what it found (git or not, a rules file, notes folders, a to-do list) and which of
three starting points this is: an empty folder, a project with no system for tasks, or one with a system of its own.
Then it asks one question at a time, as [SETUP.md](../SETUP.md) says. Its quick route proposes pieces 1, 2, 3, 5 and 6.

## Installing the plugin and turning it on

Pieces 5 to 7 need the plugin. Type two lines in your own terminal, in the project's folder, not in Claude Code:

    claude plugin marketplace add saberhq/human-in-the-way --scope local
    claude plugin install human-in-the-way@human-in-the-way --scope local

`saberhq/human-in-the-way` is this repository on GitHub. It carries its own plugin listing, so Claude Code fetches the
plugin from here; `--scope local` installs it for this one project.

Then turn it on, in Claude Code itself. In a new session in that folder, type the line below in the prompt box; the
`!` runs it as your own command. It switches the kit's hook on for this folder. Setup's last message gives you this
line with your choices added after `init`:

    ! hitw init

Then say `/setup`. It carries on where setup stopped, once you let it read `SETUP.md` in the plugin's folder.

## What you type day to day

Plain words, mostly. `pick up T1` gives a session a task. Five slash commands come with the plugin: `/setup` takes
setup up where it stopped, `/desk` shows on one screen what needs you, `/handoff` has a session that stops leave a
hand-off, `/dashboard` opens the dashboard, and `/away` keeps a one-hour prompt cache warm while you are away.

The plugin also brings a command-line tool, `hitw`. In Claude Code's default mode, it asks you before each call unless
you took setup's eight lines. Those leave out the turn-on, the settings, this machine's choices, removal and the
dashboard; before removal or the dashboard a session asks you too. In a mode where you told Claude Code not to ask, it
does not.

## What setup writes, in detail

- **Pieces 1 to 4** are written from the `templates/` folder of this repository. No Python of the kit runs for them.
  Setup keeps a list of what it added in a hidden folder, `.ledger/`, which you may commit. The only changes to a
  file that was there are marked blocks, in your rules file and with some pieces in `.gitignore`. In a git project you
  see what it added in `git status`. The guard of piece 4 is a short shell script that git runs at each commit; you
  put it in place yourself, from two lines that setup shows.
- **Three settings of Claude Code** are offered, each shown first in its file: an auto-compact window, transcripts
  kept longer, and eight lines that let sessions run the kit's tool without a prompt each time.
- **Three choices for the dashboard on your own computer** are explained by setup and switched on by you, never by
  a session: a fixed address that you can bookmark, a sign-in that is remembered, and each session's detail read
  from Claude Code's own files. On macOS you can also keep the dashboard running after a restart. Each is one
  command that setup shows you; `hitw settings` lists them.

## Taking it out again

- One piece: ask a session to remove it; it follows [SETUP.md](../SETUP.md#removing-a-piece), shows each deletion
  first, and never deletes a task, a hand-off, an idea or a note. The rules by hand: [rules](rules.md#how-to-remove-it).
- The plugin, in the project's folder: `claude plugin uninstall human-in-the-way@human-in-the-way --scope local`.
  Out of every project on this machine at once: `claude plugin marketplace remove human-in-the-way --scope local`.
- Everything: remove each piece, uninstall the plugin, delete the `.ledger/` folder, and delete what setup added to
  Claude Code's settings: the eight `Bash(hitw …)` lines in `.claude/settings.local.json`, `autoCompactWindow` there
  and `cleanupPeriodDays` in `~/.claude/settings.json` if you took them. Removing the dashboard takes out its service (by
  hand: `launchctl bootout gui/<uid>/<label>`, and the two files `hitw doctor` names); your browser keeps its sign-in.
- Updating ([how](updating.md)), in the project's folder: `claude plugin marketplace update human-in-the-way`,
  then `claude plugin update human-in-the-way@human-in-the-way --scope local`, then start Claude Code again.
