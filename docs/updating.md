# Updating

## What the kit knows, with no network

The kit never asks a host whether a newer release exists. It knows three things: the installed kit's version and
release date (`hitw --version`); the version that set this project up, `kit_version` in `.ledger/config.json`; and
how long ago the installed kit was released, by this machine's clock.

## What it says, and where

Each of three sentences is said only while it holds: in `hitw --version`, `hitw doctor` (its `kit:` line) and
`hitw settings`, first on `/desk`, under the dashboard's Flags as `kit`, and over the footer's last cell, which links
the newer release's page when ahead, the release list when old. A version that is not three whole numbers says nothing.

- **Behind**: set up with an older kit; `/setup` shows what it would bring up to date, changing nothing before your yes.
- **Ahead**: set up with a newer kit than this one (on another machine, or in a clone); it gives the two commands below.
- **Old**: the installed kit was released more than 180 days ago by this machine's clock (a clock set before the
  release says nothing). It says how many months, and gives the two commands.

## Updating by hand

In your own terminal, in the project's folder: the first refreshes the marketplace's list, the second updates the
plugin, and the new version loads when you start Claude Code again:

    claude plugin marketplace update human-in-the-way
    claude plugin update human-in-the-way@human-in-the-way --scope local

## Letting Claude Code update it

Claude Code can update a plugin by itself, per marketplace, and that is off for this kit's marketplace until you
turn it on: in a session, `/plugin`, the Marketplaces tab, the kit's marketplace, auto-update. It then updates the
plugin in the background some minutes after your first message, so the files you reviewed can change on disk; the
new version loads at the next launch. Setup shows you the switch and changes no setting.

## After an update, and an older kit

`/setup` runs `hitw manifest`, which marks each recorded file and block `current` (as this kit writes it), `earlier`
(an older release's, as recorded), `changed` (your edit, or a block an agent wrote, which the kit cannot rebuild) or
`missing`; setup offers each `earlier` one again, leaves each `changed` one, writes nothing before your yes, then
records the installed version as `kit_version`. Nothing a newer kit wrote in `.ledger/` is written over: `doctor`
says so, a newer manifest or turn-on is not used (no removal; the kit stays off), newer record lines are skipped.

## The always-on dashboard

On macOS, the dashboard's login service runs the kit its pointer names. After an update, the next session to start in
the project, or `hitw dashboard`, points it at the newer kit and starts it again; until then it is down from the minute
Claude Code marks the old version's folder. After an uninstall it stays down: remove it first with
`hitw dashboard service remove`, or later with `launchctl bootout gui/<uid>/<label>` and the deletion of its two files.
