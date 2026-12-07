---
name: away
description: Keep this conversation's prompt cache warm while the person steps away for a few hours, with one-shot keep-alive prompts every 50 minutes, so that coming back does not pay to write the whole conversation into the cache again. Use when the person says /away, "away 2h", "keep this warm", or that they are stepping away and will come back to this session.
---

# Away

Claude Code keeps a conversation in its prompt cache for a limited time after the last request. A
return after that time pays to write the whole conversation into the cache again. A short prompt
inside that time reads the cache cheaply and starts the time again. This skill sends such prompts.

It is for a one-hour cache. The cache lasts five minutes or one hour, by account and settings; on a
five-minute cache, prompts 50 minutes apart do not help, so when the person knows theirs is five
minutes, say so and stop.

1. Take the hours from the person's words; 2 when they name none. Above 3 hours, first offer the
   cheaper road: write where the work stands into the task's file, then run `/compact` with what
   to keep. Schedule anyway when they say so.
2. Count the prompts: one every 50 minutes from now while it falls inside the window, so 2 for two
   hours and 3 for three.
3. Read each prompt's time from the clock, one command per prompt, so that the clock carries the
   hour, day and month over: `date -v+50M '+%M %H %d %m'` on macOS, and
   `date -d '+50 min' '+%M %H %d %m'` elsewhere; +100 and +150 for the second and the third. A
   time on :00 or :30 moves one minute later.
4. Schedule each with the `CronCreate` tool (when it is listed as deferred, load it by a tool search
   first): `recurring: false`; the cron with minute, hour, day and month pinned, such as
   `40 15 12 3 *`; and this prompt, word for word:

       keep-alive: reply with the single word ok. No tools, and no three-line report.

5. Tell the person, in a few lines: the count and the times; each job's id; that each prompt
   reads the cached conversation for a small part of what writing it again costs; that the jobs
   live only in this session, so closing it drops them; and that each adds one prompt and one `ok`
   to the conversation.

A prompt that is the keep-alive above is answered `ok` and nothing else: no tool, no report, and
nothing scheduled. The project's hook adds nothing to it: an answer the person gives on the
dashboard meanwhile waits for their next prompt.

When the person writes before the last prompt has run, start the answer by deleting every pending
one with the `CronDelete` tool, by the ids your earlier reply listed; then answer them. A job that
has already run gives an error on delete, which is harmless.

When this session has no `CronCreate` tool, not even by a tool search, say so in one line and offer
the cheaper road of step 1.
