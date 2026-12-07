# Reading notes

A reading note is one file per source read: a paper, a web page, a talk, a dataset's documentation.
It is named `YYYY-MM-DD-<slug>.md`: the day it was written, then a slug in lower-case letters, digits
and single hyphens.

To write one, copy `TEMPLATE.md` to its name and replace each word in double braces.

## The parts of a reading note

The front matter holds one key:
- `checked`: `yes` once each quote has been checked against the source, `no` until then.

Then the title line, `# <title>`, naming the source, and two sections:
- `## What the source says`: its claims, each with the sentence quoted and where it stands.
- `## What it means for the project`: what follows for the work here, with links to the ideas it
  bears on, as `[[slug]]`.

A link `[[slug]]` reaches an idea of that slug first, and otherwise the newest reading note of that
slug. The ideas themselves sit in `{{ideas}}/`.
