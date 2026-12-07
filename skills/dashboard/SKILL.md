---
name: dashboard
description: Start the project's local dashboard, which shows what needs the person, or stop it. Use when the person says /dashboard, asks to open the dashboard, or asks to stop it.
---

# Dashboard

Run each command of the tool as a command of its own: never after `cd`, and never joined to
another command with `&&` or `;`. Starting a server is the person's to approve: before you start
it, ask them in your reply and wait for their yes, whatever mode Claude Code runs in. Their "stop
the dashboard" is their yes to stopping it.

1. On their yes, start the dashboard with the tool, as a command that keeps running in the
   background (it serves until it is stopped):

       hitw dashboard

   It serves on this machine only. `hitw dashboard --no-open` does not open the browser. When a
   dashboard already runs here, or an always-on one is installed, the same command asks it for a
   new sign-in for the browser and ends within seconds. Claude Code's sandbox, when on, stops it:
   then the person starts it in their own terminal, by the tool's full path, which
   `command -v hitw` prints.
2. Tell the person that it opens in their browser by itself, already signed in, and what its four
   views are:
   - **Board**: the sessions, the newest first, and the open questions: a decision or review takes
     an answer or can be put off for some hours, a note is marked seen. The footer shows the
     repository and the kit's version; the gear (or `hitw settings`) sets the title and colour;
     where the person turned on each session's detail, a card also shows its tokens, files and log,
     and the footer the plan's usage and, when Claude Code stored it, the month's extra spend.
   - **Docs**: the project's Markdown files by folder, with a reader and a search of their text;
     a task, question, idea, file or session a file names is marked: a click on a task's id shows
     its card in place, an idea or a file opens, a session's id is copied.
   - **Tasks**: every task with its type, its parent, its owner, open questions and when it last
     moved, with a filter by type among others; a click opens it.
   - **Ideas**: every idea by status, with who proposed it and the tasks that cite it.
3. Tell them how to stop it: say "stop the dashboard", and you run `hitw dashboard stop`; it exits
   within a second. An always-on one stays stopped until the next login or the next
   `hitw dashboard`.

The tool prints the path of a launch file. You may pass that path on to the person (with
`--no-open` it is their way in, for one minute), but never open or read the launch file, and never
print what is in it.

This machine's choices (the tool's `local set`) and the always-on service (its `dashboard service`)
are the person's to type, never yours: name the line they asked about, and let them run it.

When the tool says the kit is not on in this folder, or that the dashboard is not part of this
copy of the kit, say so in one line and point at `/setup`.
