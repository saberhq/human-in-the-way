# The rules file

## What it is for

A new session knows nothing of how you work. Without a written list it guesses: it commits files another session
left half-done, waits for a yes it did not need, or acts without one it did need. Claude Code reads your rules file
(`CLAUDE.md`) at the start of every session, so one block there says it once, for every session.

## What it adds

One block between two marker lines, `<!-- ledger:rules:start -->` and `<!-- ledger:rules:end -->`, at the end of
your `CLAUDE.md`. When only `AGENTS.md` exists, the block goes there, and a new `CLAUDE.md` holds one import line,
because Claude Code reads `AGENTS.md` by itself only while no `CLAUDE.md` exists, and only from version 2.1.277.
Your own text in the file stays as it is, and the block stays under 80 lines. It holds:

- who you are and what the project is, in your own two sentences;
- what needs your go (by default: a push, spending money, deleting data, anything sent out under your name), then
  "Everything else proceeds";
- up to fifteen numbered rules, each with the problem it prevents;
- the five parts of a reply that ends a piece of work: "where we are", "what this step found", "what I need from
  you", "next steps" and "files".

A rule whose piece you did not take is left out, and you may strike any rule by its number. Setup reads your own
rules first and names each rule of the kit that contradicts one of yours; that rule is struck unless you say
otherwise. Two of the fifteen, as a session reads them:

> 5. The short list above is what needs my go. Everything else proceeds, and a fork is taken and
>    reported in the same reply. — sessions waiting for a yes they did not need, or acting without one
>    they did need

> 9. Write a number where a word of degree would stand, and check the smallest case before writing
>    "every". — claims that sound measured and are not

Rule 4 and the section on [the three lines](three-lines.md) join the block only once the plugin is installed and
turned on here, when you come back with `/setup`. With tasks and hand-offs, rule 10 has each session offer a hand-off
at its next pause once its context passes 400k tokens, before Claude Code summarizes it. Where Claude Code would
summarize near 400k, setup suggests a 700k auto-compact window for that: a message at 700k re-sends 1.75 times the
tokens of one at 400k, so a plan's limits are reached sooner, and Claude Code itself recommends its auto setting for
cost. Without a window of 700k or more, the offer comes at three quarters of the window (300k at 400k, 150k on a model
that stops at 200k).

## A day with it

Your project studies street trees and summer heat. Your rules say that deleting data needs your go. A session that
finds four sensors reading 3 °C too warm sets their readings aside, says so in its reply, and goes on: setting
aside is not on your list. Deleting the raw files is, so it asks first and waits. Its reply ends with the five
parts, so you read where things stand in the first paragraph.

## What it cannot do

- It is text that a session reads, not a lock. A session can still break a rule, and nothing in the kit stops it.
- It holds only what you agreed to. A rule you edit inside the block is yours, and goes with the block when the
  block is removed.

## How to remove it

Ask a session to remove the rules piece. It shows the block, then takes it out between its marker lines, with the
marker lines themselves. A `CLAUDE.md` that setup made only for the import line is deleted, shown first, once nothing
but white space is left in it: an empty one would stop Claude Code reading your `AGENTS.md`. A rules file that holds
anything else stays. You can also delete the block yourself: nothing else depends on it.
