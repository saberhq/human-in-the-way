# Why it is set up this way

The kit is seven pieces that your own agent adds to a project, one at a time. Each answers a way that work with
several sessions goes wrong: the list below gives five, and the table gives each piece's reason. Three words come back
all through. A hook is a script that Claude Code runs at fixed moments. The three lines are what a session ends a
piece of work with: its state, the file that holds the result, and one question for you. A hand-off is one short file
that a session leaves for the next one. The story behind these choices is told in the post
[Human in the way](https://saberh.com/sidechain/posts/human-in-the-way/).

## What goes wrong without it

With one session you can hold the thread yourself. With five, the work is fine and the way it reaches you is not:

- **You are the project's memory.** A new session starts without what the one before it knew, unless it is written in
  a file. So every thread lives in your head, and with ten threads your head is the first thing to fail.
- **Nothing reports up.** A session writes its files and stops. You learn that it is done, stuck or waiting by opening
  it and asking.
- **A reply reads as a log of the work.** It lists what changed. Coming back to a thread, you need where it stands,
  what was found and what you have to decide.
- **The default is to ask.** A careful session tends to stop at each step that looks like a decision, and it stands
  still until you answer.
- **Everything is read again.** Each request sends the whole conversation to the model, so whatever a session has read
  is sent again at every turn and counts against your plan's usage.

## The reason behind each piece

| piece | the choice | the reason |
|---|---|---|
| [Rules](rules.md) | one block that every session reads at its start, each rule with the problem it prevents | A rule every session must follow has to be put in front of every session. A rule without its reason is the first one skipped. |
| [Tasks and hand-offs](tasks-and-handoffs.md) | a file per task, with a permanent id, its plain words, a next step and a log; a hand-off when a session stops | The thread moves out of your head into a file that a new session reads before it does anything. The id is permanent so that a log line, a question or another file can point at the task. |
| [Ideas](ideas.md) | one file per idea for its whole life, with dated outcomes and a "revisit if" | A dead idea is not tried again blind, and a negative result is not lost. |
| [Two repositories](two-repositories.md) | the why in a private repository inside the public one, with a guard that git runs at each commit | An ignore file alone gives that folder no history of its own, and a file git already tracks there stays public. A sentence asks for a boundary, and a script checks part of it: see [what it cannot do](two-repositories.md#what-it-cannot-do). |
| [The three lines](three-lines.md) | the three lines at the end of a piece of work, which a hook files; with the plugin, a short text at each session's start that tells it its id and what is open | You read one state and one question, not a conversation. Each decision or review comes with the session's own recommendation. A script does the filing, so no session has to remember it. |
| [Dashboard](dashboard.md) | one local view of the sessions, the questions, the tasks, the ideas and your documents in the folders you list | Record files are not for reading raw. One place shows what waits for you: first the questions a session waits on, then the rest. |
| [Helpers and review](helpers-and-review.md) | four helper agents with narrow roles; review (a second reader for work that needs one) in four tiers, the first of which is none | The agent that finds a claim should not be the one that checks it. Review costs usage, so it goes where an error would otherwise survive. |

## Choices that run through all of it

- **Plain files.** A conversation ends and a file stays. In a git project, git also records what each session changed
  in the files it tracks, and a line in a task's log can point at the exact file or commit.
- **A short list of what needs your yes, and everything else proceeds.** By default the list holds a push, spending
  money, deleting data and anything sent out under your name; it is yours to edit, for what you cannot take back.
  Where there are two ways to go on anything else, a session picks one, says so in the same reply, and goes on.
- **One shape for a reply.** It opens with where the thread stands, in mostly the same words each time, so that you
  recognise the thread at a glance. Then come what was found, what is needed from you, the next steps and the files.
- **Small sessions.** A long session re-sends its own length at every turn. Hence the hand-off that a session offers
  as it grows, and `/away`, which keeps Claude Code's one-hour prompt cache (its stored copy of the conversation) warm
  while you are away.
- **Setup only adds, and asks first.** It never moves, renames or deletes a file of yours, and it changes one only by
  adding a marked block. It installs nothing and changes no setting without your yes, and each piece comes out on
  request.
- **The kit's own code reaches no host.** It handles your project's records, so it sends no telemetry and uses
  Python's standard library only. Its dashboard reads Claude Code's record of your sessions only where you turn that
  on. What a session sends to the model, and what the two web helpers fetch, is Claude Code's own traffic.
- **A script does what a rule would leave to memory.** A hook files the three lines that a session writes, and the
  guard refuses a public commit that adds or changes a file under the private folder. Neither is a lock.
