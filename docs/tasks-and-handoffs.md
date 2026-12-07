# Tasks and hand-offs

## What it is for

A new session knows only what it is told. Without one file per piece of work, two sessions do the same work, and
each new one works out again what the last one knew. A session that stops halfway takes its decisions with it
unless it writes them down where the next one looks.

## What it adds

In the folders you choose (by default `tasks/` and `handoffs/`): a `README.md` and a `TEMPLATE.md` in each, and a
first task, `tasks/T1.md`, unless setup copied your to-do list into tasks instead. With git, when you choose to keep
these folders on this machine, a `folders` block in `.gitignore` keeps them out of the repository. A folder you
already use for tasks stays yours: the kit's files go into a new folder by a free name.

- **A task** is `tasks/T<n>.md`. Its front matter: `id`, `title`, `type`, `status` (`open` or `retired`), `priority`
  (`p1` to `p3`), `parent` (the task it is part of), `hold`, `opened` and `retired`. Then a lede of one to four lines
  and six sections: `## In plain words`, `## Goal`, `## Context`, `## Where`, `## Next step` and `## Log`. A new id
  is the highest used outside the kept blocks, plus one; it is never reused, and a task is retired, not deleted.
- **The task types** are the words setup asked for, `task_types` in `.ledger/config.json`: by default `build`,
  `measure`, `write`, `review`, `research` and `ops`, ten at most. The dashboard's Tasks view filters by them.
- **A kept block** of ids, `hitw task reserve T40-T49 --for T12`, is for T12's parts: `--parent T12` takes its next
  id, `--id` a free one; outside blocks, `--id` fills only an unused id below the next. `hitw task ranges` lists them.
- **A log entry** is one line per session that moved the task: `- YYYY-MM-DD · what moved · <short id>`.
- **A hand-off** is `handoffs/YYYY-MM-DD-t<n>-<slug>.md`, with six parts: the thread in plain words, start here,
  current state, decisions, next steps, pointers. The session that takes it adds
  `Taken by session <short id> on YYYY-MM-DD.` under the title; the file is then frozen, a later stop writes anew.
- **The point of a hand-off.** Each session offers one at its next pause once its context passes 400k tokens, before
  Claude Code summarizes it. Where Claude Code would summarize near 400k, setup suggests a 700k window for that
  reason: a message at 700k re-sends 1.75 times the tokens of one at 400k, so a plan's limits are reached sooner, and
  Claude Code itself recommends its auto setting for cost. Without a window of 700k or more, the offer comes at three
  quarters of the window (300k at 400k, 150k on a model that stops at 200k).

## A day with it

Your project studies street trees and summer heat. In the morning you type `pick up T3`, the task that cleans the
sensor readings. The session reads `tasks/T3.md`: its plain words, its next step and the last lines of its log. With
the plugin, the hook also records that this session holds T3 and names the file and the newest hand-off. By late
afternoon the drift rule is half-written, and you say `/handoff`. The session writes
`handoffs/YYYY-MM-DD-t3-drift-rules.md`, adds a line to T3's log, and ends its reply as `returned`, with no question. The next
morning, in a new session, you say `pick up T3` again, and that session starts from the hand-off.

## What it cannot do

- An owner records who took a task, not a permission: a second claim is recorded and shown, never refused.
- `pick up T<n>` takes a task only as a prompt's first line: not when a `?` follows the id, when the line names a
  choice (`T12 or T13`) or is quoted, nor, with the tasks piece on, a task with no file.
- Claude Code also runs the prompt hook for scheduled prompts, helpers' reports and messages from other sessions. A
  first line of `pick up T<n>` in one of those takes the task too.
- After `/clear`, the session has a new id: type `pick up T<n>` to take the task up again.
- A session silent for over 30 days counts as ended, so its task is free for the next pick-up.
- A hand-off is frozen by agreement. Nothing stops a later edit of the file.
- Without the plugin, nothing records who holds a task: the rules file and the task's log are the record.

## How to remove it

Ask a session to remove the tasks piece. No task and no hand-off is ever deleted, the first task and the copies of a
to-do list included. A `README.md` or `TEMPLATE.md` goes only while it is byte for byte the kit's template, and a
folder only when recorded and empty. Rules 3 and 10 leave the rules block when it is written again. Without the
`folders` block, folders kept out of the repository show as untracked, so one careless `git add` could commit them.
