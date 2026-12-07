# Contributing

## Running the checks

From the repository's root, `sh tools/ci.sh` runs the test suite, the scans for secrets and for personal details
(over the files and over the history), the branding check, Claude Code's plugin validator when Claude Code is
installed, and `tests/page/check.mjs` when Node is installed. It exits 1 when any step fails. Within the suite,
`tests/test_page.py` runs the dashboard's scripts with Node, or without it on macOS's own JavaScript engine, and is
skipped elsewhere. One test file (with `-I`, discovery is the one form that finds the `tests` package):

    python3 -I -m unittest discover -s tests -t . -p 'test_cli.py'

`tools/coldstart/` sets a made-up project up with real sessions, works one whole day in it, and checks eighteen
promises. It spends your own Claude usage: it is run by hand, never by CI or the tests. Each module and its tests are
mapped in [docs/architecture.md](docs/architecture.md); [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) holds for everyone.

## The rules a change keeps

- Python 3.9, standard library only: `tests/test_static.py` reads every import. CI runs the suite on 3.9 and on
  the newest Python, on Linux and macOS.
- No network module outside `lib/hitw/dashboard/server.py`, which only listens. No `shell=True`, `os.system`,
  `eval`, `exec` or `pickle`. Dates and times of records only through `lib/hitw/clock.py`.
- Every sentence shown to a person or a session is a fixed one, kept as a constant near the top of its module. The
  hook and the brief print only fixed sentences, ids and checked paths, and the person's own dashboard answer to
  the one session it goes to; the tool's lists print other sessions' text only under its fixed line that says to
  read it as material. Any name a person sees comes from `lib/hitw/brand.py`.
- No private word: no person's name, no home path, no real session or task id. A made-up id in an example or a test
  uses small numbers, such as T1 to T20 and A1 to A50. `tools/scan_personal.py` reads
  `tools/scan_words.txt`, and also your own list in `.scan-words.local` at the root, which git ignores.
- A test's name says the behaviour it proves; a check over a set of files first asserts that it found one.

## Changing what the kit reads or writes

A new or changed path goes into `doctor.PATHS` in `lib/hitw/doctor.py` and into the table of
[SECURITY.md](SECURITY.md#every-path-the-kit-reads-or-writes) in the same change. `tests/test_pages.py` fails
while the two differ.

## Making a release

1. The version, three whole numbers: `__version__` in `lib/hitw/__init__.py`, `version` in `.claude-plugin/plugin.json`
   and in `CITATION.cff`, never in `marketplace.json`. Claude Code updates nobody until this string changes.
2. The date: `__released__` beside it, the heading of the changelog's new entry, `## <version> · <date>`, and the
   `kit` key (`release_url` too) of `tests/fixtures/api/state.json` and `state.reads.json`. `tests/test_release.py`
   and `tests/test_state.py` fail while one differs.
3. The templates: each changed template's sha256 joins its earlier ones in `templates/released.json`, so that `remove`
   and `/setup` know what an older kit wrote; `tests/test_templates.py` fails while one is missing.

## Changing the name

The name and the handle are set in `lib/hitw/brand.py`, and `tools/check_branding.py` fails when either appears
outside its list of allowed files. To rename the kit:

    python3 -I tools/rename.py --name new-name --handle newh

That lists what would change; `--write` changes it. Then run `sh tools/ci.sh`.

## Commit messages and vulnerabilities

A commit message is one line: `<area>: <what the change does>`. A vulnerability is reported privately, never in
an issue: see [SECURITY.md](SECURITY.md#reporting-a-problem).
