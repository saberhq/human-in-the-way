# The dashboard's answers on the demo

Each file is what the server answers for the demo project (`demo/`, laid down by `tools/make_demo.py`) when the
clock is pinned at `2026-03-12T15:30:00+00:00` and the project's folder is named `street-trees`. The server's tests compare its real
answers with these files, and the page's tests draw from them.

| file | request |
|---|---|
| `state.json` | `GET /api/state` |
| `tasks.json` | `GET /api/tasks` |
| `task.T3.json` | `GET /api/task?id=T3` |
| `ideas.json` | `GET /api/ideas` |
| `docs.json` | `GET /api/docs` |
| `doc.sensor-drift.json` | `GET /api/doc?path=docs/sensor-drift.md` |
| `asks.json` | `GET /api/asks` |
| `ask.A1.json` | `GET /api/ask?id=A1` |
| `docsearch.json` | `GET /api/docsearch?q=Canopy` |
| `prefs.json` | `GET /api/prefs` |
| `writes.json` | the seven `POST` requests, each with its body and its answer |
| `errors.json` | every refusal's code and status |
| `state.reads.json` | `GET /api/state` with this machine's choices set (a fixed port, a remembered sign-in, `reads.claude_code` on) and the made-up records of Claude Code's under `tests/fixtures/conversations/demo/` recorded for two sessions and one helper; `repo` is a sample, not read from the demo |
| `session.log.json` | `GET /api/session/log?session=8b2d4f60` on the same |
| `session.files.json` | `GET /api/session/files?session=8b2d4f60` on the same |

In `state.json` the reading choice is off, so no card carries `title`, `model`, `tokens`, `started`, `last_active`
or `children`, and `usage` and `repo` (the demo is no repository) are null. A card carries those keys only where
something was read; a key inside them with nothing to show is null.

The `POST /api/settings` of `writes.json` sets the demo's accent and answers the state's `project` as it then
stands; it changes `config.json` and no record.

The demo is laid down with no `.ledger/prefs.local.json`, so `prefs.json` holds no entry; the `POST /api/prefs` of
`writes.json` changes no other answer.

Two rules for reading them:

- A value written as the string `"<any>"` is not compared: it is a sentence another module owns (the one a
  session is told when its report is refused), or a value that depends on the machine (a file's `changed` time in `docs.json`).
- Everything else is exact: the keys, their order in a list, and the values. Ages (`age_s`) are whole seconds
  from the stored time to the pinned clock.
- `kit` in `state.json` is the installed kit's version and release date beside the demo's `kit_version`, with the
  addresses of its release pages and the sentences the footer's hover shows; a release changes the version, the date
  and the release page's address (`CONTRIBUTING.md`, "Making a release"). The pinned clock is before the release date, so
  `age_days` is null and `old` false.
