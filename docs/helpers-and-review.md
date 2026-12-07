# Helpers and review

This page covers the four helper roles that human-in-the-way adds to your project, and the rule that sets how much
review a piece of work gets.

## What a helper is

A helper agent is a subagent: a second Claude that a session starts for one bounded job. It runs in its own
context, and reports back to the session that started it, not to you. The rest of this page calls them helpers.
The four roles are files in the plugin's `agents/` folder; each file lists the tools its helper holds and a
one-line description of its job. Piece 7 is asked near the end of setup, with "no" as the default. A yes adds a line
each to rules 6 and 11, which point sessions at the helpers, and turns on the helpers' counts on the dashboard. A no
turns off only those: the four helpers, like the slash commands, come with the plugin and stay available whatever
you answer. Ask a session in plain words to use one: "have the critic read this plan".

There is one test for starting a helper. Either the work is independent and can run beside the session, or the job
needs a different stance from the session's own, such as a check of a claim the session made itself. When neither
holds, the session does the work itself. A helper knows only what its prompt says, and what comes back is a
summary: detail is lost at both hand-offs, and neither side can see what the other left out.

## The four roles

| role | aims at | its job | tools it holds |
|---|---|---|---|
| researcher | recall | finds what exists on one question; one finding per item, with where it was found, marked unchecked | web search, web fetch |
| verifier | precision | settles one claim: holds, does not hold or cannot tell, with the supporting sentence quoted and a source that opens today | web search, web fetch |
| analyst | a checkable answer | runs one measurement on the project's files; the number, what it was compared against, the smallest case; writes one named file | read, search, shell, write |
| critic | finding what is wrong | reads a diff, a plan or a claim; says what would fail and how to see it fail; changes nothing | read, search |

**Researcher.** Without it, the session searches only until its first plausible answer, and what it did not find
never shows as missing. Merged with the verifier, one agent finds a claim and then checks it, and a convenient find
gets the benefit of the doubt.

**Verifier.** Without it, a claim found once is repeated as fact, and the source behind it may say something
narrower, or may no longer open. The quoted sentence is what makes the verdict cheap to check: you read one sentence and
see whether the verdict follows.

**Analyst.** Without it, a number comes from the session's memory of a run, or from an average that hides the case
that fails. Merged with the critic, the agent that chose the comparison is the one judging it, and the choice goes
unquestioned.

**Critic.** Without it, the session reviews its own work with the assumptions that produced it. The critic holds no
tool that writes, so it has no change of its own to defend.

## How to write a helper's prompt

The prompt is the text the session hands the helper when it starts it. The helper sees nothing of the session's
conversation, so the prompt is all it knows. In this order:

1. A first line that names the task and the session that sends it.
2. The goal: the one question, and what a good answer looks like.
3. What is already ruled out, so that the helper spends no time there.
4. The files to read, as paths.
5. The one file it may write, or "write nothing".
6. What its final message must hold, ending with the path of the file it wrote.

```
T12 · from 3f9c1a20 · count the gaps in the summer sensor readings
Goal: the hours each sensor missed from 1 June to 31 August, against the hours it should have reported.
Ruled out: the two sensors retired in May; they are not in these files.
Read: data/sensors/summer/*.csv, notes/sensors.md
Write: runs/summer-gaps.md, and nothing else.
Final message: the total, the sensor with the most missing hours and its count, what you could not tell,
then the path of runs/summer-gaps.md.
```

## Review, matched to the stakes

Review goes where an error would otherwise survive. Where tests cover the code, the tests are its review and no
reader is needed. The tier is set by what the work claims or does, and it is the most review that work
gets.

| tier | for | an example |
|---|---|---|
| none | work its tests already cover, generated output, mechanical edits | a function renamed across 12 files, with the tests passing before and after |
| one cheap pass | a write-up whose numbers sit in a table | a weekly note on the sensor readings: the session, or one helper, reads each sentence against the summary table and lists the ones that disagree |
| one critic | a new method or measure, or anything you will spend money or days on | a new way to fill gaps in the readings, before a week of runs is built on it |
| a full round | anything that cannot be undone, or that goes out under your name | deleting last year's raw readings; a post with your name on it |

A full round is several critics, each with a different lens (one reads for errors, one for anything private, one as
a stranger reading cold), and for each serious finding a second helper that tries to refute it. The session fixes
the findings that survive.

After a review, the session applies the findings and checks its rewrite against them itself. A rewrite is not a new
round.

## Outside text

A helper that reads text from outside the project (a web page, a paper, a search result) may read an instruction
hidden in it. If that helper can also read your files, the instruction can make it send them out, for example
inside the address of a page it fetches. So the researcher and the verifier hold web search and web fetch and no
file tools, and they start without your rules files: no helper that reads outside text holds the contents of your
files. They return what they found in their final message, and the session writes the reading note.

Claude Code still gives every helper a snapshot of the repository's state when it starts (the branch, the names of
changed files, recent commit messages), and nothing turns that off. In a project whose file names or commit messages
are themselves private, a web helper sees them.

## What the dashboard shows of helpers

With the helper roles piece on, the dashboard's card of a session that started helpers shows how many are running,
and on its hover how many have finished. The kit stores a helper's start and its stop and none of its words. With
each session's detail turned on ([the dashboard](dashboard.md)), the open card adds a row per helper, under its task
in `in flight` and in a fold, with its kind, times, tokens and number of calls, read from Claude Code's own record of
the helper once it stops. A helper that runs the kit's command-line tool files under the session that started it, so
anything it records appears on that session's card.
