# The three lines and the ledger

A session ends a piece of work with three lines (its id, task and state, the result's file, one question for you), so
you need not read conversations. A hook files them in the ledger, the record files in `.ledger/`, where each question
gets an id (`A12`) that outlives its session. The brief is the fixed text the hook prints at a session's start. It
needs the plugin and the turn-on; `/setup` then adds rule 4 to the rules block.

## The grammar, as the hook reads it

    STATUS · <short id> · <T<n> or —> · <running|waiting|returned> · expect_by HH:MM · waiting_on: <who>
    → <the file that holds the result>
    ASK: <decision|review|fyi> — <the question?> rec: <what the session would do>

- Only the STATUS line is required. The short id is the first 8 characters of the session's id (12 when two share
  8), told in the brief; `—`, `–` or `-` as the task means none. `expect_by` is when the session expects to report
  next, `waiting_on` who it waits on; a dash after either means none, on a `waiting` line too.
- Also taken: `|` for `·`; `->` for `→`; `–`, `-` or `:` after the ask's type; `expect by` or `expect-by`, each with
  an optional colon; `H:MM`. `expect_by` and `waiting_on` come in either order.
- It counts only as the reply's last lines, flush left (up to three spaces) and outside any code block. Refused, with
  one fixed reason told at the next prompt: those lines fenced, quoted or indented; an id not its own; another state;
  `waiting` without a decision or review; a decision or review lacking `?` or `rec:`; an ASK with no type; text after
  the block. A fenced copy with text after it is an example; it, and the same block again within 120 s, file nothing.

## The seven events

| event | what the hook does |
|---|---|
| SessionStart | records the session and prints the brief; tidies the records (below) when `status.jsonl` is between 1 MiB and 8 MiB |
| UserPromptSubmit | records the session as running; on `pick up T<n>`, the claim; tells, once, a refusal and your answer. A scheduled turn, a helper's report coming back and a message from another session count as prompts too |
| Stop | reads the reply's last lines, files the block and opens its question; prints nothing |
| Notification | marks a running session idle when Claude Code reports it idle at its prompt (`idle_prompt`); a session waiting at a permission prompt stays running |
| SubagentStart | with the helper roles piece on, records that a helper started, with no text |
| SubagentStop | with the helper roles piece on, records that it stopped; its last reply is never stored |
| SessionEnd | records the session's end |

**Told and never told.** The brief holds the session's short id, the grammar, each open question's id, type, task,
age and asker, the task it holds with its file, and the newest hand-off; never a question's words, a recommendation,
a title, a nickname or other words a session wrote. The hook's one free text is [your answer](dashboard.md#how-an-answer-reaches-a-session).

## A day with it

On T3 of your street-trees project, a session whose brief gave it the id `3f9a1c2e` ends as below; `/desk` lists `A7`.

    STATUS · 3f9a1c2e · T3 · waiting · expect_by 17:00
    → docs/sensor-drift.md
    ASK: decision — Drop the four sensors that drift past 1 °C at night? rec: drop them and list them

## Limits of use

- With every session still open, an event passes 300 ms at about 11,000 status lines and an end its 1 s limit at about
  80,000 (on a Mac). A time over a day ahead of the clock is no event. A window closed without ending the session may
  record no end; the session then shows as idle, quiet after 24 hours, ended after 30 days.
- A block that finds the records busy is not filed, and its session is told at the next prompt; an idle notice, a
  helper's event or an end that finds them busy is only logged. A helper that calls the tool files under its session.
- A tidy moves the lines of sessions that ended over 7 days ago into two archives, which only grow and are never
  read. Past 8 MiB a start does not tidy; `hitw doctor` says so, and `hitw doctor --tidy` does it.

## How to remove it

Ask a session to remove the reporting piece; the records stay in `.ledger/` until you delete them.
