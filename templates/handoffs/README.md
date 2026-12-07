# Hand-offs

A hand-off is one page that a session writes when it stops in the middle of a task, for the session
that takes the task up next. It points at files and copies nothing from them.

## The name

`YYYY-MM-DD-t<n>-<slug>.md`: the day it was written, the task's id in lower case, and a few words in
lower-case letters, digits and hyphens. For example `YYYY-MM-DD-t12-gap-filling.md` for task T12.
The newest hand-off of a task is the one to read when the task is picked up.

## The parts

To write one, copy `TEMPLATE.md` to its name and replace each word in double braces. The title line
is `# Hand-off for T<n>: <title>`, then six sections in this order:
- `## The thread in plain words`: what the task is doing, and why, in a short paragraph.
- `## Start here`: the first file to read, and the first thing to do.
- `## Current state`: what is done, what is running, what is broken.
- `## Decisions`: what the person has already decided, so that it is not asked again.
- `## Next steps`: one line each.
- `## Pointers`: the files, each as a path from the project's root.

## Taken, then frozen

The session that takes a hand-off up adds one line under the title:

    Taken by session <short id> on YYYY-MM-DD.

After that line the file is frozen. A session that stops later writes a new hand-off.
