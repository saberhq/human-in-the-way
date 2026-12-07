# How the code is laid out

A map: what each file under `lib/` does, how a report travels from a session's reply to the dashboard and back, and
where each test lives. The rules a change keeps are in [CONTRIBUTING.md](../CONTRIBUTING.md).

## The ways in

- `hooks/hooks.json` names seven events. For each, Claude Code runs `hooks/run.sh` with `/bin/sh`, which leaves at once where the
  project has no `.ledger/`, finds `python3`, and starts `lib/hitw_main.py` with `hook` and the event.
- `bin/hitw` is the tool's launcher; it starts the same entry file with the command it was given.
- `lib/hitw_main.py` stays readable by any Python 3, checks the version, and hands over to `hook.main` or `cli.main`.
- On macOS, the always-on dashboard's login service runs one fixed `/bin/sh` line that starts `bin/hitw dashboard
  --service` in the project's folder, from the kit its pointer names.
- `skills/` holds the five slash commands, each a `<name>/SKILL.md` the session follows: /setup, /desk, /handoff,
  /dashboard, and /away (`skills/away/`), which keeps a session's prompt cache warm with timed prompts.

## The modules of lib/hitw/

| module | what it does |
|---|---|
| `brand.py` | the kit's name and handle, the only place they are set |
| `clock.py` | the one clock; a test pins it |
| `paths.py` | where things are, and the checks a path must pass before the kit touches it |
| `config.py`, `settings.py` | the settings that travel with the repository, the turn-on that stays on this machine, this machine's choices with the one check that settles them, and the six accents' names (`config.py`); the `settings` command's lines, and the one write of the header's title and the accent into `config.json` (`settings.py`) |
| `accounts.py` | the other accounts on this machine, counted by the kit itself |
| `store.py` | the records' gate, the one lock, append-only lines, the mark under this machine's key, the logs |
| `statusblock.py` | the parser of the three lines and of `pick up T<n>`: no clock, no file |
| `fold.py` | the current picture, folded from the five record files; nothing here writes |
| `sessions.py` | the writers for sessions, their status lines and helpers, and the tidy |
| `asks.py` | the writers for questions: open, answer, close, and the three that write for the person: an answer, a close, a put-off |
| `claims.py` | the writers for claims: who took a task and who handed it back |
| `hook.py` | one entry for every event; records what the event says and prints only fixed text, ids and paths |
| `brief.py` | the brief a session is handed at its start |
| `refs.py` | the three references a text may carry: `T12`, `A12`, `[[slug]]`; and the shape of a session's id |
| `frontmatter.py` | the reader and writer of the `key: value` block at the top of a Markdown file |
| `files.py` | a project's Markdown files: found, read with a cap, outlined, written new |
| `tasks.py`, `handoffs.py`, `ideas.py` | the three kinds of file: reading, the next id, a new file, the check; for tasks also their types, their parents, an id chosen with `--id` and the blocks of ids `task reserve` keeps for a task's parts |
| `markdown.py` | the kit's own Markdown reader: text in, HTML that can only show text out; a code span that holds only a task's, question's or session's id, an idea's slug or a listed file's path becomes a link |
| `manifest.py` | every file and block the kit added, the setup's writers, and removing a piece |
| `doctor.py` | `doctor.PATHS`, the list of what the kit reads and writes, and the checks that it can work here |
| `desk.py` | what the tool prints from the picture: the desk, the sessions, the questions |
| `service.py` | the always-on dashboard's login service on macOS: its file, its pointer, install, remove, status, and moving the pointer to a newer kit |
| `release.py` | the installed kit's version and date beside the project's `kit_version` and the clock: behind, ahead or old; it reaches no host |
| `cli.py` | the command-line tool: its parser and every command |
| `dashboard/server.py` | the dashboard's server on 127.0.0.1 and ::1: sign-in, the state as JSON, files and pictures, the text search, a session's log and files, the person's writes |
| `dashboard/signin.py` | the remembered sign-ins, as hashes in `.ledger/signin.local.json` |
| `dashboard/state.py` | the dashboard's answers, built from the records, the settings and the Markdown files |
| `dashboard/readers/place.py`, `dashboard/readers/records.py`, `dashboard/readers/usage.py`, `dashboard/readers/repo.py`, `dashboard/readers/trial.py` | the readers, on a worker: with `reads.claude_code` on, Claude Code's records of the project's sessions, kept in memory (`place.py` the shapes a recorded path must fit and the walk that opens it, `records.py` the counts, files, prompts and log, `usage.py` the usage key of `~/.claude.json` and the account it names); `repo.py` the footer's repository cells, from git with every route closed by which a repository could run a program; `trial.py` a crash test that names only classes of error |
| `dashboard/prefs.py` | what the dashboard remembers between launches, in `.ledger/prefs.local.json`; only its server reads it |
| `dashboard/static/` | the dashboard's front end: plain scripts and style sheets with no build step, `reader.js` the one way the server's rendered HTML gets in, and the Geist fonts under their own licence (`fonts/OFL.txt`) |

## How a report travels

1. A session ends its reply with the three lines. At Stop, Claude Code hands the hook the reply's text; the hook
   never opens the conversation's file (with `reads.claude_code` on, it records its path, which only the server opens).
2. `hook.run` asks `store.gate` whether the kit may write here and `config.load` whether the reporting piece is on.
3. `statusblock.parse` reads the reply's last lines against the session's short id: a block, a refusal, or nothing.
4. Under the one lock, `sessions.file_block` opens the question with `asks.open_ask` in `.ledger/asks.jsonl`, with
   the next free id, and appends the status line to `.ledger/status.jsonl`. A refusal is stored as its reason.
5. The dashboard's server answers the signed-in browser from `dashboard/state.py`, which reads `fold.load`.
6. The person answers; the server's answer route has `asks.answer_for_person` append it, marked with this machine's key.
7. At that session's next prompt, `hook.py` takes the picture's untold answers, only those with a true mark, prints
   each in a fixed frame, and records with `sessions.told` that it was told.

## Where the tests live

- `tests/test_<module>.py` for a module above; `tests/test_server.py` and `tests/test_state.py` for the dashboard;
  `tests/test_readers.py`, `tests/test_readers_place.py`, `tests/test_readers_records.py`, `tests/test_readers_repo.py`
  and `tests/test_readers_usage.py` for its readers, over the made-up records of `tests/fixtures/conversations/`;
  `tests/test_fixtures.py` checks that the fixtures agree with each other, `tests/test_icon.py` the kit's icon.
- `tests/test_page.py` checks the dashboard's front end; it runs the scripts of `tests/page/` with Node, or without it
  on macOS's own JavaScript engine, and skips them on a system that has neither; `tests/test_accents.py` the accents.
- `tests/test_static.py` reads every import; `tests/test_ground.py` the manifests, the hook table and the launchers.
- `tests/test_setup.py`, `tests/test_skills.py`, `tests/test_templates.py`, `tests/test_demo.py`: the interview, the
  skills, the templates and the demo, which `tools/make_demo.py` lays down with a git history and made-up conversations.
- `tests/test_pages.py` and `tests/test_front_door.py`: the pages, their links and the commands they show.
- `tests/test_tools.py` the scans and the rename; `tests/test_coldstart.py` the cold start's own tool.
- `tests/support.py` holds what the tests share; `tests/fixtures/` the demo's records, hook inputs, the dashboard's
  answers, schemas and hostile Markdown.
- `tools/coldstart/` runs real sessions and is run by hand, never by the tests.
