# Tasks

One file per task, named by its id: `T1.md`, `T2.md`, and so on. A new task takes the highest id ever
used plus one. An id is never reused, and a task file is never deleted: a finished task is retired.

To start a task, copy `TEMPLATE.md` to `T<n>.md` and replace each word in double braces. To take a
task up in a session, the person says `pick up T<n>`. A task has one owning session at a time.

## The parts of a task file

The front matter, between two `---` lines, one `key: value` a line:
- `id`: the task's id, the same as the file's name.
- `title`: one line, in double quotes.
- `status`: `open` or `retired`.
- `priority`: `p1`, `p2` or `p3`.
- `hold`: empty, or one word that says what the task waits on.
- `opened`, `retired`: dates written YYYY-MM-DD; `retired` stays empty while the task is open.

Then the title line, `# T<n> · <title>`, a lede of one to four lines (what, and where), and six
sections in this order:
- `## In plain words`: what the task asks and why it matters, in two short paragraphs. A reply
  that opens or ends a piece of work takes its first part from here.
- `## Goal`: what done looks like.
- `## Context`: why now and what was tried, each line pointing at a file.
- `## Where`: the files and folders the work touches.
- `## Next step`: the one thing a session picking this up does first.
- `## Log`: one dated line per session that moved the task, newest last, in the form
  `- YYYY-MM-DD · what moved · <short id>`. The short id is the first 8 characters of the session's id.

A task is named as `T<n>` in any file; a hand-off for it sits in `private/handoffs/`.
