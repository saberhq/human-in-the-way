# Security

## In short

- **It reads** your project's task, idea and note files and the folders you name, its own records in `.ledger/`, and
  what Claude Code hands its hook. Only if you turn it on, the dashboard also reads Claude Code's own record of each
  session of this project, and keeps what it reads in memory only.
- **It writes** the files and marked blocks setup shows you first, its records in `.ledger/`, the dashboard's title
  and colour when you change them, and, only from a command you type, this machine's choices and, on macOS, a login
  service that keeps the dashboard on.
- **It runs** Python, git (read-only), `claude --version`, your browser, and on macOS `dscl` and `launchctl`. Setup,
  when Claude Code runs it, reads the auto-compact window with one `claude -p "/autocompact"` run.
- **It never** reaches a host, sends telemetry, stores a reply's text, runs a file of your project, or hands one
  session's words to another as an instruction.
- **It asks first**: no setting of Claude Code changes without your yes, each shown first in its file.
- **It cannot stop** a program that runs as you: such a program can do whatever you can.

## The words used here

This file is written to be checked against the code. Each claim says what holds it: a test under `tests/`, a scan
under `tools/`, or, where nothing does, that it is a limit. In it, "the person" is whoever turned the kit on in a
project on their machine; "a session" is a Claude Code session; "the records" are the files in `.ledger/`; "the hook"
is the script Claude Code runs at each of seven events; "the tool" is the command-line tool, `hitw`; "the setup
agent" is the person's own agent following `SETUP.md`; "a tidy" moves the record lines of sessions that ended more
than 7 days ago into archive files, at a session's start or on `hitw doctor --tidy`; "this machine's choices" are the
dashboard's fixed port, a remembered sign-in, reading Claude Code's files, and `shared_ok`, kept in
`.ledger/config.local.json` and set only with `hitw init name=value …`, `hitw local set name=value …` or
`hitw settings set name=value …`.

## Who it is built to be safe against

1. **A hostile web page** open in the person's browser. The dashboard listens on the loopback only, 127.0.0.1 and
   ::1, at a new port at each launch unless the person fixed one. It refuses a request that names another host,
   gives no data without its cookie and a token (sent in a header for data, and as a key in the address, new at each
   start, for a picture), and refuses a write from another origin (`tests/test_server.py`).
2. **A hostile file inside the project**, such as Markdown that holds a script. The dashboard's reader escapes all
   text and writes tags from a fixed list only; raw HTML shows as text; a link whose text names another host, and a
   picture inside an outside link, show as text; a code span is a link only to an address the kit builds itself, for
   a task, a question, an idea, a listed file or a session its records know (`tests/test_markdown.py` `CodeSpans`);
   the dashboard's policy runs its own scripts only (`tests/test_markdown.py`, with a corpus of hostile files;
   `tests/test_server.py` for the policy). The reader's output enters the dashboard through one function,
   `App.reader` in `reader.js`. Every other text from the files and the records (a title, a question, a name, a
   file's name) passes one escaping function before it enters the dashboard's markup, which carries no `style`
   attribute, no handler and no inline script (`tests/test_page.py`: its checks of the scripts, and its run of
   `tests/page/`, which draws every view from answers whose every string is hostile and fails on any tag, attribute
   or address the dashboard's own code did not write). It sends a write only for a question or session its last
   answer holds (`tests/page/check_home.js`). No file of the project runs as the kit (`tests/test_cli.py`,
   `tests/test_ground.py`).
3. **A project cloned from a stranger**, with a `.ledger/` of its own. Nothing is recorded, served or removed until
   the person turns the kit on with `hitw init` on this machine, and the turn-on is bound to the folder's path and
   to the inode of its `.ledger/`. `init` refuses a folder whose records already hold lines. Every path in the two
   files that travel must stay inside the project, and none of this machine's choices travels: a `dashboard.port`
   in `.ledger/config.json` is ignored and `hitw doctor` names it. `remove` deletes a file only while its bytes are
   one of the kit's templates as filled for this project, the current one or an earlier release's
   (`templates/released.json` lists the sha256 of each), or while a file setup made to hold a block holds nothing
   but white space once the block is out. It takes a block out only from a file and with a marker the piece writes a
   block into, and only while the block, its marker lines included, is the text the kit would write there now or
   has the sha256 the manifest recorded for it; any other block is left, and the dry run lists it as `changed since
   setup, left alone` or `not a block this piece writes, left alone` (`tests/test_cli.py`,
   `tests/test_manifest.py`). A line marked as the person's that does not carry a true mark under this machine's key
   (below) is never handed to a session, whether it came with the project or arrived later, as when a `git pull`
   writes a tracked record file over the person's own (`tests/test_hook.py` `StrangersRecords`,
   `tests/test_fold.py` `ForeignAnswers`).
4. **A session that read a hidden instruction**, in a web page or a file. What the hook prints is fixed text, ids
   and checked paths, and one text of the person's: their answer from the dashboard, word for word, to the one
   session it goes to. No question, recommendation, task title or nickname that a session wrote reaches another
   session through the hook or the brief (`tests/test_hook.py`, `tests/test_brief.py`). The tool's lists (`desk`,
   `asks`, `ask show`, `status`, `task list`, `idea list`) do show other sessions' words to the session that runs
   them, under one fixed line that says to read them as material, never as instructions. No command of the tool
   writes an answer marked as the person's, and the lines it does mark are a session's relays
   (`tests/test_cli.py` `test_no_route_through_the_tool_writes_an_answer_as_the_person`). What it cannot stop is
   below.
5. **Another user of the same machine.** `init` makes `.ledger/` mode 0700 and its files 0600. The kit refuses a
   records folder or file that is a link, has a second name or belongs to someone else, and pauses where group or
   others can write (`tests/test_store.py`, `tests/test_paths.py`). The dashboard's sign-in code is in a file of
   mode 0600, never on a command line. The dashboard holds both loopback addresses at its port, so no other program
   answers `localhost` there while it runs (`tests/test_server.py` `Loopbacks`). On a machine with other accounts a
   fixed port and a remembered sign-in are refused unless the person sets `shared_ok=yes` (`tests/test_config.py`
   `Settle`), for the reason given under "A fixed port", below.
6. **Two sessions writing at the same moment.** Every writer of the record files holds one lock, `.ledger/lock`, and
   adds whole lines; `init`, `local set`, `settings set` and `remove` replace the three settings files by writing a
   new file and renaming it over the old one, without the lock, except that a kept block of task ids, the title and
   the accent are written into `config.json` under it. Fifty writers at once get fifty distinct question ids and
   fifty lines (`tests/test_asks.py`), and a tidy that runs among fifty writers loses no line
   (`tests/test_sessions.py`).
7. **Hostile text inside a conversation**, with `reads.claude_code` on. Claude Code's record of a session holds web
   pages and tool output. Every string the dashboard draws from one passes the same escaping function (of a reply's
   text, only its bold and code spans are kept as marks, and its task and question ids and relative `.md` paths
   become tokens), and nothing from a conversation is used as a path, a pattern, an id or a command
   (`tests/test_readers.py` `Hostile`). A title and a model are cleaned to one line of 120 characters and only drawn:
   never put into the nickname box, printed by the tool or the hook, or stored. A file's path from a conversation is
   shown as text and opens in the reader panel, and from there in Docs, only when it passes the Docs view's own
   check. "The person's prompts" in a session's log are only the lines the person typed: a tool's result, a hook's
   text, another session's message and a summary are never shown as theirs (`tests/test_readers_records.py`
   `OwnPrompts`).

## The mark on the person's lines

- **The key.** The turn-on, `hitw init`, writes 32 random bytes as `key` in `.ledger/config.local.json`, a file of
  mode 0600 that stays on this machine and out of git. A turn-on already in force keeps its key: `init` on a folder
  already on, `local set` and `settings set` write only this machine's choices beside it. Each new turn-on holds a
  new key, which also ends every remembered sign-in (`tests/test_config.py` `TheKey`).
- **What carries a mark.** Every answer, close, put-off, nickname and archive line the dashboard writes for the
  person, every answer a session relays through the tool, and every line in which the hook records that it handed an
  answer on; besides the records, the hook's `file` lines, what the dashboard remembers and its remembered sign-ins.
  The mark is an HMAC-SHA256 of the line under the key (`tests/test_store.py` `Marks`, `tests/test_server.py`
  `test_every_line_written_for_the_person_carries_a_true_mark_under_this_machines_key`).
- **What it decides.** An answer is the person's, and handed to a session, only with a true mark; a relay is a
  reason to act only with a true mark from the session that asked. An answer or a relay without a true mark is drawn
  as "not written by the dashboard on this machine", a close, put-off, nickname or archive line without one is
  skipped, and none is handed on or counts as answering its question (`tests/test_hook.py` `StrangersRecords`,
  `tests/test_fold.py` `ForeignAnswers`). A `file` line without one is never opened. Without a key the dashboard
  writes nothing for the person and the tool records no relay, and each says so (`tests/test_server.py`
  `test_with_no_key_every_write_is_refused_as_off_and_nothing_is_written`, `tests/test_asks.py`
  `test_with_no_key_the_askers_relay_is_refused_and_nothing_is_written`).
- **Where the key goes.** It is never printed, logged or sent: not by the hook, the tool, `doctor` (which says only
  whether there is one), `local show` or the dashboard (`tests/test_hook.py`
  `test_the_key_is_in_no_hook_output_and_no_log`, `tests/test_cli.py`
  `test_no_route_through_the_tool_writes_an_answer_as_the_person`, `tests/test_doctor.py`
  `test_it_says_only_whether_the_turn_on_holds_a_key_and_never_the_key`, `tests/test_server.py`
  `test_the_key_is_in_no_answer_of_the_dashboard`).
- **What its strength rests on.** On the turn-on: a stranger who writes a `config.local.json` of their own, with a
  key they know, turns the kit off unless it names this folder's real path and the inode of its `.ledger/`, which
  they would have to know (`tests/test_hook.py`
  `test_a_stranger_who_writes_over_the_turn_on_as_well_turns_the_kit_off_and_nothing_is_recorded`). Against a
  program that runs as the person, it is no defence: see the first limit below.

## Every path the kit reads or writes

`hitw doctor` prints the same list. The first two columns are `doctor.PATHS` in `lib/hitw/doctor.py`, entry for
entry, and `tests/test_pages.py` fails when the two differ. "Travels" means it can be committed and pushed with
the project. `~/.claude` stands for the folder `CLAUDE_CONFIG_DIR` names, where it is set.

| path | what it holds | who writes it | travels with the repository |
|---|---|---|---|
| `.ledger/` | the project's records folder; `init` makes it, mode 0700 | the setup agent, or `init` | no; its three files below do |
| `.ledger/.gitignore` | keeps every record out of git but the three files that travel | the setup agent, or `init` | yes |
| `.ledger/config.json` | travels with the repository: which pieces are on, the folders, what needs the person's go, the word in the dashboard's header and its colour, the task types and the kept blocks of task ids | the setup agent, or `init` when absent; `remove` turns a piece off; `task reserve` adds a kept block of task ids; `settings set` and the dashboard's settings page set the header's title and the accent | yes |
| `.ledger/manifest.json` | travels with the repository: every file or block the kit added | the setup agent; `remove` drops the entries it removed | yes |
| `.ledger/config.local.json` | this machine only, mode 0600: the kit turned on for this folder, the key that marks what the dashboard writes for the person, and this machine's choices (a fixed port, a remembered sign-in, reading Claude Code's files, shared_ok); the key is never printed or sent; `init` and `local set` write it | `init`, `local set` and `settings set`, typed by the person; `remove dashboard` clears its dashboard choices | no |
| `.ledger/prefs.local.json` | this machine only, mode 0600, marked with the turn-on's key: what the dashboard remembers between launches (the theme, the folds, the filters and the words left in them, the files pinned or last read and the heading last read in a file, the session picked); no question's or answer's text, no words typed into an answer or a name box | the dashboard | no |
| `.ledger/signin.local.json` | this machine only, mode 0600, marked with the turn-on's key and bound to the port: while the sign-in is remembered, each signed-in browser's cookie and token as SHA-256 hashes and when each ends, 30 days after its sign-in; never a secret | the dashboard; `dashboard signout` and `remove dashboard` empty or delete it | no |
| `.ledger/asks.jsonl` | the questions, their answers, closes and put-offs, appended only | the hook, the tool, the dashboard | no |
| `.ledger/status.jsonl` | each session's state; between two tidies it only grows, and a tidy moves whole lines of sessions long ended to its archive | the hook; a tidy | no |
| `.ledger/claims.jsonl` | who took a task and who handed it back, appended only | the hook, the tool | no |
| `.ledger/sessions.jsonl` | each session's sighting, nickname, archive mark and, while `reads.claude_code` is on, the path of its Claude Code record and of each helper's (a `file` line, marked), appended only | the hook, the tool, the dashboard | no |
| `.ledger/helpers.jsonl` | each helper's start and stop, with no text; between two tidies it only grows, and a tidy moves whole lines of sessions long ended to its archive | the hook; a tidy | no |
| `.ledger/status.archive.jsonl` | the status lines a tidy moved, byte for byte; only added to, never read | a tidy | no |
| `.ledger/helpers.archive.jsonl` | the helper lines a tidy moved, byte for byte; only added to, never read | a tidy | no |
| `.ledger/status.jsonl.new` | present only while a tidy writes the live status file anew | a tidy | no |
| `.ledger/helpers.jsonl.new` | present only while a tidy writes the live helpers file anew | a tidy | no |
| `.ledger/.config.json.new` | present only while `remove`, `task reserve`, `settings set` or the dashboard's settings page replaces config.json in one step | `remove`; `task reserve`, `settings set` and the dashboard's settings page, which replace it the same way | no |
| `.ledger/.config.local.json.new` | present only while `init`, `local set`, `settings set` or `remove dashboard` replaces config.local.json in one step | `init`, `local set`, `settings set`, `remove dashboard` | no |
| `.ledger/.manifest.json.new` | present only while `remove` replaces manifest.json in one step | `remove` | no |
| `.ledger/.prefs.local.json.new` | present only while the dashboard replaces prefs.local.json in one step | the dashboard | no |
| `.ledger/.signin.local.json.new` | present only while the dashboard replaces signin.local.json in one step | the dashboard | no |
| `.ledger/lock` | the one file every writer of the record files locks | every writer | no |
| `.ledger/hook.log` | the hooks' and the tool's fixed log words, 256 KB at most | the hook, the tool | no |
| `.ledger/hook.log.1` | the hook log's one older copy | the hook, the tool | no |
| `.ledger/dashboard.log` | the dashboard's fixed log words, 256 KB at most | the dashboard | no |
| `.ledger/dashboard.log.1` | the dashboard log's one older copy | the dashboard | no |
| `.ledger/run/` | while the dashboard runs: its port, launch and ready files; the requests left for it (stop, open, signout, restart); the choices of its last start; under the service its count of starts, the mark of an asked-for restart and the code of its last refusal; the pause mark; the busy marks; `init` stops a running dashboard and empties it when it turns the kit on | the dashboard; `dashboard stop`, `open` and `signout`; the hook; the tool; emptied by `init` | no |
| `.ledger/run/busy-<session id>` | empty: that session's last block found the records busy; its next prompt removes it | the hook | no |
| `<tasks folder>/T<n>.md` | task files: read by the tool, the hooks and the dashboard; `task new` writes one | the person and the sessions; the setup agent writes the first; `task new` | as chosen at setup |
| `<handoffs folder>/*.md` | hand-offs: read; `handoff new` writes one | the sessions; `handoff new` | as chosen at setup |
| `<ideas folder>/*.md` | ideas: read | the person and the sessions | as chosen at setup |
| `<reading folder>/*.md` | reading notes: read | the person and the sessions | as chosen at setup |
| `<each docs folder>/**` | Markdown files and pictures the dashboard's Docs view shows: read only | the person; the kit writes nothing there | the person's choice |
| `CLAUDE.md, AGENTS.md` | the rules file: setup writes a marked block into it, `remove` takes it out; a `CLAUDE.md` setup made only for the import, `remove` deletes once it holds nothing but white space | the person; the setup agent adds the block | when the person commits it |
| `.gitignore` | setup may write a marked block into it, `remove` takes it out | the person; the setup agent adds the block | when the person commits it |
| `.<name>.new beside the rules file or .gitignore` | present only while a marked block is written into that file, which then replaces it in one step | `remove` | no |
| `.git/hooks/pre-commit` | the guard of the two-repository piece, placed by the person at setup; `remove` deletes it only while it is byte for byte the kit's template, filled with this project's folder | the person, from the lines setup shows; setup then records it | no: git copies no hook |
| `every path in .ledger/manifest.json` | read to check it; `remove` deletes a file only while it is byte for byte one of the kit's templates, or a file setup made for a block once it holds nothing but white space, and never a task, hand-off, idea or note | the setup agent | as each file does |
| `<plugin folder>/hooks/hooks.json` | the hook table, read by `doctor` | the plugin's install | not in the project |
| `<plugin folder>/pieces/*.json` | what each piece adds and what its removal cannot undo, read | the plugin's install | not in the project |
| `<plugin folder>/templates/**` | the text setup writes into a project, read | the plugin's install | not in the project |
| `~/.claude/projects/<folder>/<session id>.jsonl` | Claude Code's own record of a session; read by the dashboard's server only while `reads.claude_code` is on, from the path the hook recorded, under the folder named `projects` that the hook's input names (Claude Code's is `~/.claude/projects`); never written, and nothing read is stored or handed to a session | Claude Code; the kit never writes it | not in the project |
| `~/.claude/projects/<folder>/<session id>/subagents/…/agent-<id>.jsonl` | Claude Code's own record of a helper; read the same way, from the path the hook recorded at the helper's stop | Claude Code; the kit never writes it | not in the project |
| `~/.claude.json` | Claude Code's settings; with CLAUDE_CONFIG_DIR set, the .claude.json inside the folder it names, whatever folder that is, ~/.claude included; while `reads.claude_code` is on, and only when the sessions' records sit in the `projects` folder that goes with it, the server reads two keys of it, `cachedUsageUtilization` (the plan's usage as Claude Code last stored it) and `oauthAccount.accountUuid` (the usage is shown only while it names that account), and nothing else leaves the read | Claude Code; the kit never writes it | not in the project |
| `<plugin folder>/.orphaned_at` | Claude Code's mark of an uninstalled or updated-away version: the service's line and its server look for it, and stop | Claude Code, at an update or an uninstall | not in the project |
| `~/Library/LaunchAgents/hitw.dashboard.<12 hex>.plist` | macOS, the always-on dashboard only: the login service's file, mode 0600; `dashboard service install` writes it, `dashboard service remove` and `remove dashboard` delete it while it is the kit's | `dashboard service install`, typed by the person | not in the project |
| `~/Library/Application Support/hitw/services/<label>` | macOS, the always-on dashboard only: one line, the kit's folder the service runs; folder 0700, file 0600; the hook moves it forward to a newer installed kit; removed with the service, and the folder once empty | `dashboard service install`; the hook moves it forward | not in the project |
| `/Library/Preferences/com.apple.loginwindow.plist` | macOS: read for whether the Guest account is on, when the kit counts the other accounts | macOS; the kit only reads it | not in the project |
| `/etc/passwd` | Linux: read to count the other accounts | the system; the kit only reads it | not in the project |

The setup agent also reads the files of the project it looks at in step 0 of `SETUP.md` (a rules file, notes folders,
a to-do list, `.claude/settings.json`, `.git/hooks/`). It writes no file into `.git/`. On a yes to each, shown first,
it writes three settings: one key, `cleanupPeriodDays`, into the person's own `~/.claude/settings.json`; eight lines
under `permissions.allow` in the project's `.claude/settings.local.json`, which let sessions run the tool's everyday
commands without a prompt each time; and, with tasks and hand-offs, one key, `autoCompactWindow`, in the project's
`.claude/settings.local.json` (for a project that is a subfolder of its repository, Claude Code keeps that file at
the repository's root). To read that window before and after, the setup agent, when it is Claude Code itself in this
project, runs `cd <the project> && claude -p "/autocompact" --no-session-persistence`, once each time step 5 is
asked: a print run of the person's own Claude Code, which runs this project's hooks as the setup session already
does, leaves no transcript and, where the kit is already on, is recorded as a short session. Any other agent runs
nothing: it reads `autoCompactWindow` from the project's `.claude/settings.local.json`, else its
`.claude/settings.json`, else the person's `~/.claude/settings.json`, and asks the person to type `/autocompact` in a
Claude Code session. A first line that does not begin `Auto-compact window` counts as no answer. It writes none of
this machine's choices: it shows the line for the person to type.

Besides these files, the kit starts these programs. `git`: at a session's start and at each command of the tool that
opens the records, to check that the records stay out of git (two seconds at most); and from the dashboard's server,
at most once a minute, for the footer's cells about the repository (below). `claude --version`, from `hitw doctor`.
The system's opener, to open the sign-in file in the browser. On macOS, `/usr/bin/dscl`, to count the other accounts
(from `init`, `local set` and `settings set` when a fixed port or a remembered sign-in is set or in force,
`local show`, `settings`, and `doctor` where the dashboard piece is on or a choice is set); and `/bin/launchctl`, for
the always-on dashboard only: `dashboard service install`, `remove` and `status`, `hitw dashboard` when the service
is installed and not running, and the hook at a session's start, only after it moved the service's pointer (two
seconds at most). `hooks/hooks.json` starts the hook with `/bin/sh`. Before Python starts, the two launchers call
`/usr/bin/uname`, and on macOS `/usr/bin/xcode-select`, when the Python they found is `/usr/bin/python3`, and the
tool's launcher calls `readlink` when it was started through a link. Claude Code itself keeps the plugin's files
under `~/.claude/plugins/` and, with `--scope local`, its entry in the project's `.claude/settings.local.json` (at
the repository's root for a subfolder).

## What the kit never does

- **Reach a host.** No module that can call out is imported outside `lib/hitw/dashboard/server.py`, which only
  listens; a test reads every import of `lib/` and `tools/` (`tests/test_static.py`). `.claude-plugin/plugin.json`
  declares no host. The dashboard tells the browser not to look up an outside link's host ahead of a click
  (`X-DNS-Prefetch-Control: off` on every answer, `tests/test_server.py`), and an outside link in a rendered file
  holds no address until it is clicked, so neither pointing at it nor pressing it starts a lookup
  (`tests/page/check_reader.js`, which `tests/test_page.py` runs with Node, or on macOS with the system's own
  JavaScript engine). git is run so that a repository's own settings cannot make it fetch (below). The plan's usage,
  and the month's extra spend when Claude Code stored it, are shown as Claude Code last stored them: the kit never
  asks for them anew and causes no call. It never checks whether a newer release exists; the footer's link to a
  release's page, as every outside link, holds no address until it is clicked (`tests/page/check_core.js`). Claude
  Code's auto-update for the kit's marketplace is the person's switch, off by default, which setup only points at
  ([updating](docs/updating.md)). It sends no telemetry.
- **Read a conversation's file unless the person turned that on.** The hook never opens the file Claude Code names in
  its input; while `reads.claude_code` is on, it records that file's path and nothing else, on a marked `file` line
  (`tests/test_hook.py` `RecordedPathNeverOpened`). Only the dashboard's server opens it, from a line with a true
  mark, when the path fits one of three exact shapes under a folder named `projects` that is the person's and that
  others cannot write, walked one part at a time without following a link and checked as a plain file of the person's
  (`tests/test_readers_place.py`). Of `~/.claude.json` it reads two keys, `cachedUsageUtilization` and
  `oauthAccount.accountUuid` (the usage is shown only while it names that account), and nothing else of the file
  leaves the read (`tests/test_readers_usage.py`). Nothing read is written to a file or handed to a session: a
  sentence planted in a conversation is found in no file under `.ledger/`, no hook output and no line the tool prints
  (`tests/test_readers.py` `Planted`).
- **Store a reply's text.** From a reply the hook keeps only the three lines' fields: the state, the task, the
  times, who it waits on, the file it points at, and the question with its type and recommendation. A test checks
  every stored line against the list of keys, and a sentence planted elsewhere in a reply is found in no file
  (`tests/test_hook.py`). A helper's last reply is never stored.
- **Run a file of the project.** Python starts with `-I`, so a planted `json.py` or `hitw/` in the working folder or
  on `PYTHONPATH` is not imported; the code holds no shell, `eval` or `exec` (`tests/test_cli.py`,
  `tests/test_ground.py`, `tests/test_static.py`). git is run with every route closed by which a repository's own
  files could make it run a program (below).
- **Fail on a character, or misread a newer kit's file.** A string anywhere in a file the kit reads (the two
  settings files, the manifest, a record line, a hook's input, a write's body, the dashboard's memory) that holds
  half of a UTF-16 pair on its own, written in JSON as `\ud800` to `\udfff`, is a bad value: in the settings and the
  manifest that entry is ignored and `hitw doctor` names it; a record line holding one is skipped and counted; a
  hook's input holding one is logged as `bad-input` and nothing is filed; a write holding one is refused as
  `bad-request`. The dashboard's header word is the one exception: such a character is dropped from it, as every
  hidden character is. Every JSON answer of the dashboard is written in ASCII, with escapes, so no text from a file
  or a record can make an answer fail. When an error escapes the hook, its class name, and nothing else of it, is
  written to `.ledger/hook.log`. A file of `.ledger/` that a newer kit wrote (its `v` is higher than this kit knows)
  is never written over: the travelling settings are still read key by key and `doctor` notes them as newer; a newer
  manifest is not read, so nothing is removed; a newer turn-on keeps the kit off here; a newer record line is
  skipped and counted; the dashboard's memory reads as empty and a write to it is refused as `newer`.
- **Change a setting without a yes.** `SETUP.md` holds no download and no pipe into a shell (`tests/test_setup.py`);
  the three settings it offers are each shown first, in their file, and added only on a yes. The eight lines leave
  out `init`, `local`, `settings`, `remove`, `dashboard` (its `service` included) and `doctor --tidy`
  (`tests/test_setup.py` `Permissions`). The tool changes no setting of Claude Code.

## Who may do what

- Only the dashboard's write handlers write an answer, a close or a put-off marked as the person's
  (`tests/test_server.py`; for the put-off, `tests/test_asks.py` `PutOff` and `tests/test_state.py`
  `PutOffOnTheDashboard`). A put-off changes nothing a session is told.
- The tool's `ask answer` records the person's words as relayed, only for the session that asked the question, and
  marks the line; where the turn-on holds no key it records nothing (`tests/test_asks.py`; a relay counts as one to
  act on only with a true mark: `tests/test_fold.py` `WhoAnswered`).
- The tool's `ask close` is taken from the session that asked, the session that holds the question's task, or a
  caller with no session id, which is a terminal outside Claude Code (`tests/test_asks.py`). A line typed after `!`
  at a session's prompt carries that session's id, as the session's own commands do.
- A plain `hitw init` in a folder whose records came with it is refused, and the refusal prints a line for the
  person to paste into a terminal of their own, outside Claude Code: `init --keep-records`, with the folder and the
  tool by their full paths. `hitw init --keep-records` called with a session id, `! hitw init --keep-records`
  included, is refused and tells the session to hand it to the person (`tests/test_cli.py`). The pairs of
  `init name=value …` are checked only after those refusals, so they are no way around them. `init` stops a running
  dashboard before it empties `.ledger/run/`, and refuses, emptying nothing, when it has not stopped within 5
  seconds (`tests/test_cli.py` `InitChoices`).
- One check settles every set of choices, for `init`, `local set` and `settings set` alike: a remembered sign-in
  needs a fixed port; a fixed port or a remembered sign-in needs `shared_ok=yes` while other accounts exist; the port
  cannot be cleared while a service is installed; an unknown name or a bad value writes nothing
  (`tests/test_config.py` `Settle`, `tests/test_cli.py` `Local`, `tests/test_settings.py` `SetMachine`).

## The dashboard on a machine that several people use

What the sign-in gives:

- It listens on 127.0.0.1 and ::1, at the same port, and does not start when either is taken (a machine with no ::1
  gets 127.0.0.1 and one log word). Another user who reaches its port gets refusals and no data.
- The sign-in code is in `.ledger/run/launch.html`, mode 0600 in a folder of mode 0700, never on a command line. It
  works once, within 60 seconds, and the file goes at the first sign-in. `hitw dashboard open` asks a running
  dashboard for a new one; up to 4 browsers are signed in at once, each with its own cookie and token, and a fifth
  drops the oldest; `hitw dashboard signout` signs every browser out (`tests/test_server.py` `Browsers`).
- Data needs a cookie (`HttpOnly`, `SameSite=Strict`) and a token sent in a header, each compared in constant time;
  a picture needs the cookie and a key in its address that is new at each start, since a picture's request cannot
  carry the header; the dashboard's own files need the cookie only. A web page in another tab, a server on another
  port of this machine, and a site whose name points at 127.0.0.1 cannot use them: the first two lack the token,
  the last fails the host check, and none can send a write with a matching origin. A browser without the cookie
  gets a page with no script and no data that says: "Not signed in. In the project's folder, run `hitw dashboard
  open`."
- By default each launch draws a new port from 49152 to 65535, so what another program left in the browser for an
  earlier address is unlikely to apply. What the dashboard remembers is the exception: it is handed to each
  launch's address at sign-in, and each address keeps its own full copy in the browser's storage until the
  browser's site data is cleared. The person may fix the port, so that a bookmark works: `hitw local set
  dashboard.port=pick` draws a port from 20,000 to 29,999 that both addresses can bind, or a number from 1024 to 65535
  is given; `dashboard.port=new` goes back to a new port at each launch.
- With a fixed port, `dashboard.remember=yes` keeps a browser signed in for up to 30 days from its sign-in, by the
  real clock and not renewed by use; a browser may drop it sooner. `.ledger/signin.local.json` holds, for each
  browser, the SHA-256 of its cookie and of its token and when the pair ends, never the secrets; it carries the
  turn-on's mark and its port, and one without a true mark, for another port or past its time reads as empty. A new
  key, another port or `hitw dashboard signout` ends every remembered sign-in (`tests/test_server.py`
  `Remembered`).
- The kit counts the other accounts itself: on macOS the accounts with an id of 501 or more but the person's, and
  the Guest account when it is on; on Linux the entries of `/etc/passwd` with an id of 1000 or more and a login
  shell. Accounts of a directory service are not seen, and programs of system accounts can bind a port too.
  Accounts it cannot count are taken as others (`tests/test_accounts.py`).
- Every answer carries `no-store`, `nosniff`, `no-referrer`, `X-DNS-Prefetch-Control: off`,
  `Cross-Origin-Resource-Policy: same-origin` and a policy that loads scripts, styles, fonts and pictures from the
  dashboard only (`tests/test_server.py`). Nothing is loaded from elsewhere (`tests/test_page.py`). The fonts,
  Geist, are files of the kit in `lib/hitw/dashboard/static/fonts/`, under their own licence, the SIL Open Font
  License 1.1, in `OFL.txt` beside them.

What it reads and writes:

- Into the records it writes only the person's answers, closes, put-offs, session names and archive marks, each
  marked, each from a click or a key of the person's; besides them, its log, its files in `.ledger/run/` and, with a
  remembered sign-in, `.ledger/signin.local.json`. It writes one fixed log word, `choices-changed`, when it starts
  with other choices than at its last start. Outside the records it writes two keys of `.ledger/config.json`,
  `dashboard.mark` and `dashboard.accent`, from its settings page (the gear in its header, `POST /api/settings`),
  with the same sign-in, token, origin and size checks as every write: each value is checked before anything is
  written (one of the six accents; one line of 40 characters at most with no hidden character), the file is replaced
  in one step under the records' lock with every other key kept, and an unchanged value writes nothing
  (`tests/test_server.py` `Settings`, `tests/test_settings.py`).
- `.ledger/prefs.local.json` holds what it remembers between launches: the theme, the folds, the filters, the files
  pinned or last read, the session picked. It is this machine's only, mode 0600, replaced in one step under the
  records' lock, 64 names, values of 8,192 characters at most, 65,536 bytes in all, and each write's body 16 KB at
  most, so a long value of text outside ASCII or of many quotes can be refused as too large and then stays in the
  browser only. It is not a record: nothing but the dashboard's server reads it, and it never holds a question's or
  an answer's text, words typed into an answer or a name box, the sign-in token or the key; it does keep the words
  left in a Tasks or Ideas filter and the heading of the section last read in a file. It is the one thing the
  dashboard writes without a click; while the records are off or paused it is neither read nor written, and what
  comes back from it is read as text from an answer. It carries a mark made with this machine's key, and a file
  without a true mark reads as empty, so one that came with a clone or an archive is never the dashboard's memory; a
  program that runs as the person can forge the mark or put back an older true file, as with every marked line. A
  copy that git lists pauses the records like any other file of `.ledger/`. A write that would make the file larger
  than it reads back is refused as `prefs-full`; a folder at the file's name answers `failed` and logs
  `prefs-blocked`.
- The word in its header is `dashboard.mark` of `.ledger/config.json`, cleaned to one line of 40 characters at most,
  the project folder's name, cleaned the same way, when absent, and escaped like any other text. The accent is drawn
  only when `dashboard.accent` is one of six names, each picking a pair of colours in the kit's own style sheet; no
  colour is read from the file, and any other value shows carmine and `hitw doctor` names it (`tests/test_config.py`
  `Accent`, `tests/test_accents.py`).
- A task's type and parent come from its file, and the task types from `task_types` of `.ledger/config.json`, ten
  words at most. A type is drawn only when it is one lowercase word of 20 characters at most, a parent only when it
  is a task's id, and a type's colour is chosen by its place in the list, never by the word (`tests/test_state.py`
  `TaskTypesAndParents`, `tests/page/check_types.js`).
- The Docs view's search reads only the Markdown files that view lists, through the same checks, 1 MB each at most,
  for three seconds at most per request, the listing of the files included. It takes the query, 3 to 100 characters,
  as plain text, never as a pattern, and answers 12 files and 3 lines of each at most, each line cut to 160
  characters and sent as plain text (`tests/test_state.py` `Search`).
- With `reads.claude_code` on, it reads Claude Code's records of this project's sessions and their helpers: the
  counts on a worker, never inside a request, only the bytes added since its last look, 64 MB of a file per pass at
  most, a line over 16 MB skipped; a session's log and files a page at a time, when the person opens them, with how
  many entries lie before each page (counted over the record's first 32 MB at most, kept in memory as one count per
  record), and with the log's newest page the newest reply's "Where we are" section, read from the record's last 8
  MB, 4,000 characters at most, and not kept. It keeps in memory the context in use, the tokens spent, the model, the
  title, the first and last times, the files read and changed as paths and line counts, and per helper its kind,
  times, tokens and calls; when the choice goes off it drops them. Claude Code calls the format of these files
  internal: any of these cells can go empty after an update of Claude Code until the kit follows, and a running
  helper's tokens appear when it stops.
- For the footer it runs git on the project's repository, and on the private one with the two-repository piece, at
  most once a minute, 10 seconds per call at most, never inside a request: the branch, commits not pushed, files
  changed and new, the last commit, and commits in 7 days, 30 days and in all. That needs no choice. git is given the repository
  by `--git-dir` and `--work-tree` (no discovery), only where `.git` is a folder of the person's, looked at without
  following a link; hooks, the file-system monitor, signatures, the `ext::` protocol, lazy fetches, every attributes
  file and every filter the repository names are switched off, every `GIT_*` variable is removed, and it runs only
  `--version`, `rev-parse`, `config --get-regexp`, `status`, `rev-list` and `log` (`tests/test_readers_repo.py`).
  With git older than 2.45, or a `.git` that is a file (a worktree, a submodule) or another user's, the cells are
  left out and the footer says why. A commit's subject is any committer's words: escaped where it is drawn, never printed
  by the tool.

What it does not give:

- **No protection against the same user.** Any program that runs as the person, a session's shell included, can sign
  in with `hitw dashboard open` at any time or read the launch file within its minute, sign the person's browser out
  by asking for a link four times, or write the records directly. Such a program can also run the hook itself and
  record, for a session, a path to a file it wrote: with `reads.claude_code` on, that file's words are then drawn in
  that session's log as the person's (`you ›`), within the dashboard and nowhere else.
- **None against the machine's administrator**, who can read any file and any memory.
- Another user can tell that a dashboard runs on a port, though not for which project.
- The token stays in the browser's storage for that address until the browser's data is cleared. While the
  dashboard serves there, only its own code runs at that address, by the policy; a program that serves the address
  while the dashboard is down can read it (see "A fixed port", below). What the dashboard remembers stays there too:
  each address keeps its own full copy, handed over at sign-in, and a program that later serves one of those ports
  in the browser can read it.
- Cookies are not kept apart by port. A program serving another port of 127.0.0.1 can overwrite the dashboard's
  cookie and so sign the person out; the header token is still needed, so this is a nuisance, not a way in.
- A flood of connections to its port delays the dashboard: it serves 32 at once, keeps 128 more waiting in order of
  arrival and closes the rest, and cuts a request not read within 2 seconds of arriving. Such requests are lost and
  the dashboard asks again at its next refresh; no record is lost, and the hook and the tool do not go through it.
- The connection is plain HTTP on the loopback. Nothing leaves the machine.

## What it cannot protect against

- **The mark answers a stranger, not a program of the person's.** Any program the person runs can write the
  records, a session's shell included. Against lines that arrive from outside (a downloaded project, a `git pull`
  that writes a tracked record file over the person's own), the mark is enough: such a line is never handed to a
  session as the person's. But a program that runs as the person can read the key in `.ledger/config.local.json`
  and mark any line it writes. Against it, "the person's answer" is a label on a line, not a proof, and when the
  hook prints "the person's answer on the dashboard, recorded text:", it says what the record holds, not who wrote
  it.
- **The turn-on is the person's act by convention, and so are this machine's choices.** Setup asks the person to type
  `! hitw init` themselves, and tells the agent never to run it for them; the tool cannot tell who typed it, since a
  `!` line carries the session's id as the session's own commands do. Its refusal of `--keep-records` from a session
  rests on the session id in the environment, which a session's shell can remove. Setup leaves `local`, `settings`
  and `dashboard service` out of the permission lines, so in Claude Code's default mode a session that runs them is
  stopped by a prompt; where the person told Claude Code not to ask, or a project's shared settings allow the
  command, a session can set a choice or install the service. So the choices stay in view: the dashboard's settings
  view, `hitw settings`, `hitw doctor` and `hitw local show` show them.
- **Who may close or relay is a courtesy between sessions, not a lock.** The tool believes the session id its
  environment holds, and a session can give another's. A close or a claim records who did it; it authorises
  nothing.
- **A fixed port is weaker than the default.** Over plain HTTP the browser hands what it holds for an address to
  whoever answers there. A program that takes the fixed port while the dashboard is down receives the cookie, can
  read the stored token and what the dashboard remembers, and can leave a service worker that answers the next
  visit, a fresh sign-in included. The dashboard answers a worker's update check with a script that removes it, and
  refuses to run under one; a worker that never checks for an update is caught only by those refusals. Such a
  program runs as the person, which gains it nothing new (it can read the key), or as another user of the machine:
  so where other accounts exist the kit refuses a fixed port and a remembered sign-in unless the person sets
  `shared_ok=yes` (`tests/test_config.py` `Settle`). A start on a fixed port binds again at once after a stop; two
  dashboards never listen on one port, and a second one for the same project says it is already running.
- **The always-on dashboard runs code from outside the project at each login (macOS).** `hitw dashboard service
  install`, typed by the person, needs a fixed port. It writes `~/Library/LaunchAgents/hitw.dashboard.<12 hex>.plist`
  (the same bytes whatever the kit's version: one fixed `/bin/sh` line, given the project's path and the pointer's)
  and a one-line pointer naming the kit's folder, loads it with `/bin/launchctl`, and waits up to 15 seconds for the
  server to say it serves, or takes it all out again and says why; `--dry-run` prints both files and the commands and
  writes nothing. The fixed line exits at once when the project has no `.ledger/`, when the pointer is missing or
  names no absolute path, when the kit's `bin/hitw` is not a plain file of the person's, or when the kit's folder
  carries Claude Code's `.orphaned_at` mark. launchd starts it again 10 seconds after a failure, five starts in ten
  minutes at most; a refusal stops it until the next login, and `hitw dashboard` and `service status` say why. At a
  session's start the hook moves the pointer to its own kit only when that is a newer version installed beside the
  one named, or the one named is gone or marked; never to a folder loaded with `--plugin-dir`, never back. Whoever
  can write the pointer, the kit's folder or the service file runs code at the person's next login: that is the
  person, as for every file in their home folder. macOS shows a "Background Items Added" notice when it is loaded.
  `hitw dashboard service remove`, or `hitw remove dashboard`, unloads it and deletes both files only while the
  service file is one the kit wrote for this folder; where the project is gone, `hitw doctor` lists the service with
  the two lines that remove it by hand (`tests/test_service.py`). On Linux the kit installs no service: `service
  install` prints the one command to put under the person's own service manager.
- **The repository cells trust a little of git.** A settings file the repository tracks and includes can change
  between the call that reads its filters and the call to `status` (one pull's worth of timing). The person's own
  `trace2.*` and `mailmap.file` settings still act; the 10-second limit bounds a hang, as it does for a named pipe
  left as an ignore file. With attributes cut off, a file of an LFS or end-of-line repository can count as changed
  until the person's next git command.
- **The clock can be set through an environment variable**, `HITW_NOW`, outside tests too, so a session can stamp
  the tool's lines with any time. A time more than a day ahead of the clock counts as no event, so a line dated far
  ahead keeps no session alive and holds no task (`tests/test_fold.py` `TimesAhead`). A dashboard started with it
  set, from a session's shell for one, keeps every question put off there out of view until it is woken, whatever
  its hours, since that clock never moves. The 30 days of a remembered sign-in and the service's count of starts
  use the real clock.
- **A hand-off's file name reaches the session that picks the task up.** The brief prints it as a path when it fits
  the pattern `YYYY-MM-DD-t<n>-<slug>.md`, and its slug is words a session chose. The files a session is told to
  read, a task and a hand-off, hold far more text that other sessions wrote.
- **One hand-written line can stop new questions.** A line holding the last question id there is leaves no id to
  hand out, and every later question is refused until the line is removed; `hitw doctor` names it.
- **A pull, an archive or a move can turn the kit off, and turning it on again leaves earlier answers behind.** The
  key lives in `.ledger/config.local.json`, inside the project. A `git pull` of a branch that tracks that file, or
  an archive unpacked over the folder, writes over it, and a project moved to another path keeps a file that names
  the old one. The kit is then off there and records nothing; a session's start, `hitw doctor` and the tool's
  commands say so in fixed sentences, and the desk says so where the file holds no key (`tests/test_hook.py`
  `TurnOnLost`, `tests/test_cli.py` `TurnOnLost`). The person turns it on again with `hitw init`, or
  `init --keep-records` from a terminal of their own where the records hold lines. That turn-on holds a new key, and
  `init` says what follows: the answers given before read as "not written by the dashboard on this machine", kept
  and shown but never handed to a session, a question answered only by them counts as open again, and the relays,
  nicknames and archive marks written before no longer count. It also drops the choices of the lost turn-on and says
  which; an always-on dashboard then stays off until the port is set again or the service is removed.
- **A pull that replaces `status.jsonl` can repeat one answer.** The hook records in that file that it handed the
  person's answer on. A `git pull` that writes the file over the person's own takes those lines with it, and a
  session still running is handed an answer it was already told once more, at its next prompt: the person's own
  words, a second time. The next session's start pauses the kit while git tracks the file.
- **A cloned project's questions are shown.** The questions and answers that came with a project, or reached its
  folder later, appear on the dashboard and in the tool's lists as material to read, and an answer marked as the
  person's that the dashboard on this machine did not write, or a relay its tool did not write, is drawn as "not
  written by the dashboard on this machine", never as the person's. Their words are a stranger's.
- **The pause where git tracks a record needs git.** A check that cannot ask git (git absent, or the folder not a
  repository git will read) lifts the pause, and the kit writes again while the file may still be tracked.
- **The hooks run as the person.** Claude Code runs a plugin's hooks outside its sandbox, with the person's
  permissions, as it does for every plugin.
- **A line can be lost under load.** A writer that finds the records busy gives up: a block is then not filed and
  its session is told at its next prompt; an end, an idle notice or a helper's event is lost, with one word in
  `.ledger/hook.log`.
- **The lock needs a file system that honours it.** Writers are kept apart by `flock` on `.ledger/lock`. The kit was
  tested on local disks only; on a network file system that ignores the lock, two writers are not kept apart.
- **The guard of the two repositories** lives in one clone, `git commit --no-verify` skips it, and it checks paths,
  not words ([two repositories](docs/two-repositories.md)).
- **A recorded path stays.** With `reads.claude_code` on, each `file` line in `.ledger/sessions.jsonl` keeps the
  absolute path of a Claude Code record, the home folder and the account name included. It stays after the reading is
  turned off and after the dashboard piece is removed, as every record line does.
- **Keeping transcripts longer keeps more.** Setup offers to keep Claude Code's transcripts for a year; the same
  setting keeps copies of edited files, debug logs and pasted text for as long. With `reads.claude_code` on, the
  dashboard can show what those transcripts hold to whoever is signed in.
- **`allow_tracked_store`** in `.ledger/config.local.json` lets git track the records, for a person who keeps them in
  a private repository. The records then travel wherever that repository goes.

## Reporting a problem

Report it privately, through this repository's private vulnerability reporting on GitHub: "Report a vulnerability",
under its Security tab. Say which version you ran (`hitw --version`) and what you saw. A report about conduct takes
the same route: see [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).
