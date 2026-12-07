---
name: setup
description: Set this project up with the kit, or carry on where an earlier setup stopped. Use when the person says /setup, asks to set the project up with the kit, or comes back after installing the plugin.
disable-model-invocation: true
---

# Setup

The interview is `${CLAUDE_PLUGIN_ROOT}/SETUP.md`. Read it in full and follow it: its promises, its
steps and its way of writing files. This skill repeats none of it; it says where to start, and that
step 9 asks the dashboard's title once, its default the folder's name (a yes writes nothing; another
word of 40 characters at most sets `dashboard.mark`), and never the colour, carmine. Step 12 ends on
one line: `hitw settings`, or the dashboard's gear, changes them and this machine's choices later.

Setup never files a question. Whatever you must ask, ask in your reply and wait for the answer. No
reply of setup, the first or a later one, ends with the three lines, even once rule 4 is in the
rules block.

Run the tool as a command of its own, such as `hitw doctor`: never after `cd`, and never joined to
another command with `&&` or `;`.

## Find where an earlier run stopped

Look before you ask anything, and change nothing while you look:

1. `.ledger/manifest.json`: the files, folders and blocks already added, by piece; never rewritten.
2. `.ledger/config.json`: the pieces taken, the folders, the rules file, the gates, the task types.
3. Whether the kit is on here: only when `hitw doctor`'s `turn-on:` line says so; a turn-on made
   for another folder came with a clone, its answers in `config.json` a stranger's: ask them again.

Then say in a few lines what is done, and carry on:

- **No `.ledger/` here**: start at step 0 of the interview.
- **A `.ledger/` with no `manifest.json`**: setup never ran here, though the kit may be on. Start at
  step 0, keeping the turn-on.
- **Pieces 1 to 4 written, the kit not on**: the plugin is installed, since this skill runs. With
  `pieces.dashboard` true, ask step 9's two questions of this machine again (where it is reached,
  each session's detail): `config.json` keeps no answer to them. Show the person the turn-on line,
  to type at the prompt themselves (the `!` runs it as theirs; the session answers what it prints),
  each yes after `init` as words, as in `! hitw init dashboard.port=pick reads.claude_code=yes`;
  with none, the line is bare:

      ! hitw init

  You never run `hitw init` for the person: a turn-on is theirs. When they have typed it, run
  `hitw doctor` and say what its `turn-on:` and `store:` lines show.
- **The kit on here**: do what is left and no more, as the interview's "Coming back" says: rule 4
  and "The three lines" when the rules piece is on and its block lacks them, shown first; a guard in
  place that the manifest lacks, recorded; then `hitw doctor`. With the dashboard on, when its
  `choices:` line says none, say that this machine's choices are off and that `local set`
  with step 9's words, after `!`, sets them. Ask nothing the first setup asked: its answers stand, a
  "no" to keeping transcripts included, and whether the private folder is a repository you see by
  looking for its `.git`. A piece at `false` that `asked` in `config.json` lacks was never asked:
  ask it once; so too the auto-compact window (`autocompact`) when tasks are on, and only then is
  its check run; when its window gives rule 10 another number, show the rule rewritten and change it
  on a yes. When `hitw doctor`'s `kit:` line says an older kit set the project up, bring it up to
  date as "Coming back" says: nothing is written before the yes.

A piece of 1 to 4 asked for now is written and recorded as the interview says, each folder too.
