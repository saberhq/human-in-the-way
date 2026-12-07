# The dashboard

With five sessions open, which one waits for you, and on what? The dashboard shows it on one screen in your browser,
served from your own machine, from the ledger and your project's files: what a session filed and what its task's file
says. Only if you turn it on does it also read Claude Code's own record of each session, for its tokens, files and log.

## What it adds

Setup adds no file for it. It needs the plugin and [the three lines](three-lines.md), and asks which folders Docs reads
(by default those of tasks, hand-offs, ideas and reading notes, plus `docs` if it exists) and, once, the title in its
header and tab (`dashboard.mark` in `.ledger/config.json`, one line of 40 characters, else the folder's name), set in
its one colour, carmine unless `dashboard.accent` names vermillion, ochre, green, teal or indigo; a click on the title
opens the Board. Say `/dashboard`, give the session your yes, and your browser opens it, signed in (Claude Code's
sandbox, when on, stops it: run `hitw dashboard` in your own terminal); if one runs, it gives your browser a new
sign-in. Say "stop the dashboard", and it exits within a second; an always-on one stays down till the next login or
`/dashboard`. A browser not signed in reads "Not signed in. In the project's folder, run `hitw dashboard open`."

## Settings, and this machine's three choices

`hitw settings` and the header's gear show the title, the colour, this machine's choices and the kit's version. The gear
saves a title on Enter and a colour on a press; `hitw settings set mark=<word> accent=<name>` sets both, and a choice as
`local set` does. Each choice is off until typed in the project's folder: after `!` in a session, or in a terminal by
the tool's full path (`command -v hitw` in a session). None travels with the project.

- **A fixed address**, so a bookmark works: `hitw local set dashboard.port=pick` (`dashboard.port=new` undoes it); with
  other accounts on this machine it needs `shared_ok=yes` ([why](../SECURITY.md#what-it-cannot-protect-against)).
  `hitw local set dashboard.remember=yes` then keeps each browser signed in for up to 30 days from its sign-in, and
  `hitw dashboard signout` signs every browser out. **Always on** (macOS) adds a login service that starts it at login
  and after a crash: `hitw dashboard service install`, typed in your own terminal; macOS shows "Background Items Added".
- **Each session's detail**: `hitw local set reads.claude_code=yes`. It reads Claude Code's record of each session and
  helper seen while it is on; nothing read is stored or handed to a session. A card shows its context and spend; opened,
  its model, title in VS Code, first and last turn, newest "Where we are", helpers, files read and changed, and log
  (your prompts, replies, tool calls). The footer adds the plan's usage from `~/.claude.json` and, when Claude Code
  stored it, the month's extra spend, with its age (`no reading` till Claude Code stores the usage). With reading off
  these cells are left out; a record not read, or a Claude Code update the kit has not followed, leaves them empty.

## The four views

The tabs read Board, Docs, Tasks and Ideas; press B, D, T or I. `/` goes to the look-up bar, which takes the id of a
task, a question or a session, an idea's slug, a hand-off or a file, and says what it is. Esc resets the tab. A click on
a file named anywhere outside Docs opens it in a panel on the right, whose `open in Docs ↗` opens Docs in a new tab.

- **Board.** On top, the tasks in flight; a click on one narrows the rest to it. On the left, a card per session still
  at work, newest activity first (ended or archived ones sit under `archived`): its id, nickname (or title in VS Code)
  and task, its state, amber when it needs a look (idle for 3 hours, `overdue`, `quiet` or `refused`), how long since
  its last activity, what it has running and its open questions. Opened, it adds its newest "Where we are" (else its
  task's plain words), `in flight` (per task it holds or names: what runs under it, what blocks it, when it moved; then
  what it waits on), `working on` (the file it last pointed at) and a nickname box. Archiving sets a card aside until
  its session stirs, unless it asked a decision or review you have not answered. Beside the cards, **Needs you**:
  decisions and reviews, blocking first, then notes (`fyi`); under it, **Flags**, the kit's checks on task and idea
  files, on sessions refused, unreported or overdue, and on the records, paused or off. The footer, one row whose least
  needed cells give way when narrow, also shows the repository (the branch, commits to push, files changed, the last
  commit, commits in 7 days, a month or its whole life, as you pick), from git run read-only at most once a minute, or
  one `repo · left out` cell with the reason (git older than 2.45, a worktree, a submodule); last, the kit's version.
- **Docs.** The listed folders' Markdown files by folder, filtered by name and title, and from three letters by their
  text too, plain and in any case. Its landing page holds the files you pinned, read last or changed this week. A file
  shows its sections and dated entries beside it, each `T<n>`, `A<n>`, `[[slug]]` and listed file's path in it a link
  (one naming nothing marked broken), as is a code span holding only one of those, an idea's slug or a session's id.
  A click stays in the view: a task's id shows its card, an idea or file opens, a session's id is copied, a question's
  id is only its name; ⌘-click opens a new tab. `[`, `]` and `F` fold the side columns and fill the screen.
- **Tasks.** Every task as a list or a board (by status, priority, type, hold or owner), its type in colour and its
  parent a link; one opens with its plain words, children, ideas, hand-offs, owner, open questions, hold and its
  problems, in its file and across tasks (a type not listed, a missing parent, a loop, another's block).
- **Ideas.** Every idea as a list or a board (by status, proposer or task), with the day it last moved; one opens with
  its claim, its tasks, the ideas it names and that name it, its outcomes and its "revisit if".

## How an answer reaches a session

Open a decision or review, type your answer, press Enter; it stays open, marked `answered ·`, until its session closes
it. That session is handed your answer at its next prompt, once, in a fixed frame (send it a message if it is idle);
once it has ended, the session that holds the task gets it, or else the next to pick the task up (the row says which),
and with no task it stays unread. Answered in the asking session's chat, your words are recorded as relayed. Each answer
says who gave it, `yours, on the dashboard` or `yours, relayed by <session>`; one marked as yours that this machine's
dashboard or tool did not write reads `not written by the dashboard on this machine`, never handed on. A decision or
review can be closed unanswered; a note has `seen`; `seen all fyi` closes those in view. `snooze` puts a decision or
review off for 4 hours, a day or three days: out of Needs you and every count till it comes back, or `wake` under the
`snoozed` chip. It stays open; nothing a session is told changes. Only a put-off this machine's dashboard wrote counts.

## A day with it

On your street-trees project, Needs you holds `A7` from T3's session, 2 hours old: "Drop the four sensors that drift
past 1 °C at night?". You read the drift notes in Docs, answer "yes, and keep their raw files", and say "go on".

## What it keeps, and what it cannot do

- It keeps its theme, folds, filters and their words, pins, last reads to the heading and picked session in your browser
  and in `.ledger/prefs.local.json`, handed back at sign-in, marked with this folder's key (a clone's copy reads as
  empty); never a question, answer, unsent reply, name, token or key, and nothing while records are off.
- It reads Markdown files of 1 MB and pictures of 8 MB at most, from the listed folders only, no folder whose name
  begins with a dot, and raw HTML as text. It links only to `http`, `https`, `mailto` or the project; an outside link
  has no address until clicked. Docs lists 500 files, and of a file 30,000 blocks or 2,000 names, at most, saying so.
- It asks for new data every five seconds, not while its tab is hidden, and never redraws a box you are typing in; typed
  words survive a redraw. A new tab of the same launch is signed in; a restart signs in anew, unless the sign-in is
  remembered. A fixed address binds again at once after a stop. Taking a session out of the archive is never refused.

## How to remove it

Ask a session to remove the dashboard piece: it deletes `.ledger/prefs.local.json` and `.ledger/signin.local.json`,
removes the always-on service and clears the three choices; your answers, the title, the colour and `shared_ok` stay.
Your browser keeps the dashboard's cookie and token until you clear its data.
