# Templates

The text of every file and block that setup can add to a project. Pieces 1 to 4 (the rules file,
tasks and hand-offs, ideas, two repositories) are written from here by the person's own agent, with
no code of the kit running. Pieces 5 to 7 come with the plugin and take nothing from here beyond the
rules block.

`pieces/<id>.json` says what each piece adds. Each entry of its `adds` names a template (`from`), its
place in the project (`to`), whether it is a whole `file` or a `block` inside a file, and the block's
`marker`. In `to`, a word in single braces is the project's own setting: `{tasks}`, `{handoffs}`,
`{ideas}`, `{reading}`, `{private}`, `{rules_file}`.

## Placeholders

A template holds these, and no others:

| placeholder | filled with |
|---|---|
| `{{reader}}` | the person's two sentences on who they are and what the project is, wrapped at 100 characters |
| `{{gates}}` | what needs the person's go, one line per item, each starting `- ` |
| `{{handoff_at}}` | `400k` when the person's auto-compact window is 700k or more (W of step 5 of `SETUP.md`, after the answer), else three quarters of W rounded down to 50k: `300k` at 400k, `150k` at 200k |
| `{{tasks}}` | the tasks folder, as a path from the project's root, with no slash at the end |
| `{{handoffs}}` | the hand-offs folder, the same way |
| `{{ideas}}` | the ideas folder, the same way |
| `{{reading}}` | the reading notes folder, the same way |
| `{{private}}` | the private repository's folder, the same way, with no space or quote mark in it |
| `{{rules_file}}` | `CLAUDE.md` or `AGENTS.md`, whichever holds the rules block |
| `{{date}}` | today, written YYYY-MM-DD |
| `{{short_id}}` | your session's short id: the first eight characters of `$CLAUDE_CODE_SESSION_ID`, or the name you were given when there is none |
| `{{kit_version}}` | the `version` in the kit's `.claude-plugin/plugin.json` |
| `{{id}}` | a task's id, `T<n>` |
| `{{title}}` | a title, on one line |

`{{id}}` and `{{title}}` appear only in a file named `TEMPLATE.md`. Copy such a file as it stands:
the session that later writes a task, a hand-off, an idea or a reading note fills those.

## Sections

A line that holds only `{{#name}}` opens a section, and a line that holds only `{{/name}}` closes it.
When `name` is on, remove the two lines and keep what is between them; when it is off, remove all of
it. `name` is a piece's id (`tasks`, `ideas`, `two_repos`, `reporting`, `roles`) or `git`, which is
on when the project is a git repository. `reporting` is on only once the piece is taken and the kit
is turned on here (`.ledger/config.local.json` exists): rule 4 and "The three lines" are written
into the rules block when the person comes back with `/setup` after the turn-on, never at the first
setup. Sections appear only in `rules/block.md` and `tasks/gitignore-folders.txt`.

## Writing a template into a project

1. Never overwrite a file that exists. When a file entry's `to` is already there, skip it and tell
   the person which path was skipped.
2. A block carries its own two marker lines. Add it at the end of its file, after one blank line,
   and make the file when it does not exist. When the file already holds that block's marker lines,
   replace only what lies between them: inside its markers a block is the kit's, and nothing outside
   them is ever changed.
3. Fill every placeholder and section, except in a file named `TEMPLATE.md`. In `rules/block.md`,
   remove the comment at its top, and leave out each rule the person struck, with its lines.
4. Record each file and block in `.ledger/manifest.json`, one entry under `entries`:
   `{"path": "tasks/README.md", "piece": "tasks", "kind": "file", "sha256": null, "marker": null,
   "added": "YYYY-MM-DD"}`, or for a block `"kind": "block"` and its `"marker"`, such as `"rules"`.
   `sha256` is null when you write without the kit's tool. Record each folder you made too, one
   entry per level, the outermost first, as `{"path": "tasks", "piece": "tasks", "kind": "folder",
   "sha256": null, "marker": null, "added": "YYYY-MM-DD"}`; never record a folder that was there
   before, so that removing a piece never deletes it.

Write the rules block again whenever a piece is turned on or off, a rule is struck, or the window
changes `{{handoff_at}}`, because its rules and sections follow the pieces and the window.

## Entries written only on a condition

- `rules/import.md`: only when the rules file is `AGENTS.md`, which is the default when the project
  has an `AGENTS.md` and no `CLAUDE.md`. It puts one import line in `CLAUDE.md`, because Claude Code
  reads `AGENTS.md` by itself only when no `CLAUDE.md` exists. When you make `CLAUDE.md` for it,
  record it as a `file` of `rules` too, beside its block: removing the piece then deletes it once
  nothing but white space is left in it.
- `tasks/first-task.md`: only when nothing was copied from a to-do list. When the person accepts
  the copy, the copies are written first, numbered after the highest `T<n>` anywhere in the project
  (`T1` when there is none), and this placeholder is not written: a person with real tasks gets
  none. Otherwise it is `T1`. The kit's tasks folder is never one that already holds the person's
  own files.
- `tasks/gitignore-folders.txt`, the `folders` block: written only when the person answers the
  tasks piece's `folders_travel` with no, that is, the task, hand-off and idea folders stay out of
  the repository. It is not asked with two repositories, whose private folder is ignored already.
  Write it again when the ideas piece goes on or off.
- `two_repos/pre-commit`: never written by setup, which writes nothing into `.git/`. The person
  places it from the two lines step 7 of `SETUP.md` shows, or adds its lines, without its first line
  and its last `exit`, above the first `exit` of a `pre-commit` hook of their own. In it,
  `{{private}}` is the private folder's path from the repository's root. Once the person says it
  is there, setup checks the file and records it in the manifest; a guard in their own hook, or
  outside the project (a project that is a subfolder of its repository), is not.

## The records folder

Setup writes three files in `.ledger/` with the first piece taken, from `ledger/`, whether or not the
plugin is installed. They belong to no piece and are not entries of the manifest.
- `ledger/gitignore.txt` to `.ledger/.gitignore`, as it stands.
- `ledger/config.json` to `.ledger/config.json`: fill `{{kit_version}}`, set each piece taken to
  `true` under `pieces`, set `dirs` to the folders chosen (`dirs.docs` to those of steps 5 and 6
  of `SETUP.md`, plus `docs` if it exists), `rules_file` to the file chosen, and `gates` to the
  person's list, and `task_types` to the types kept in step 5. Add `"asked": []` and append to it
  each question as it is answered, yes or no: the piece's id, `types` (step 5's types),
  `autocompact` (step 5's window), `transcripts` (step 11), `permissions` (the plugin's lines) or
  `updates` (the plugin's updates). Never a word twice.
- `ledger/manifest.json` to `.ledger/manifest.json`, then add the entries of step 4.
