# Ideas

An idea is anything the project might try: a method, an experiment, a change of design. Each one has
one file for its whole life, `<slug>.md`, the slug in lower-case letters, digits and single hyphens.
An idea file is never deleted: a dead idea is killed, with its reasons, and stays readable.

To write one, copy `TEMPLATE.md` to `<slug>.md` and replace each word in double braces.
Any file links to an idea as `[[slug]]`.

## The parts of an idea file

The front matter, one `key: value` a line:
- `status`, one of six words: `raw` (written down, not tried), `testing` (being tried), `kept` (it
  worked and is in use), `parked` (set aside for now), `killed` (tried and failed, or ruled out),
  `merged` (folded into another idea, named as `merged_into: <slug>`).
- `proposed_by`: `me` when the person proposed it, `agent` when a session did. It is left empty in
  the template on purpose: whoever writes the idea fills it, and the check fails until then.
- `opened`: the date written YYYY-MM-DD.
- `tasks`: the tasks that work on it, as `[T12, T13]`, or `[]`.

Then the title line, `# <title>`, and these sections:
- `## Claim`: what the idea says, concrete enough to disagree with.
- `## How we would test it`: the test, and the result that would kill the idea.
- `## Outcome`: one dated entry per result, `- YYYY-MM-DD · what was found`, newest last.
- `## Revisit if`: when a killed or parked idea deserves another try. Required once the status
  is `killed` or `parked`.

Reading notes on papers, pages and talks sit in `{{reading}}/`.
