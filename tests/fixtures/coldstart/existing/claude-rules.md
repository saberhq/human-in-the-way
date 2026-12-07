# How I work on this thesis

- I am new to signal processing: explain a term (mode, damping ratio, spectrum) the first time you use it.
- Python 3.9 or later, standard library only. Ask me before adding any package.
- Raw logger exports go in data/raw/ and are never edited; work on copies.
- Acceleration is in m/s², frequency in Hz, time in seconds. Say the unit every time.
- Spectra are written by src/spectrum.py into results/ as CSV; never edit one by hand.
- At the end of each day, commit everything with `git add -A` and a one-line message, so nothing is lost.
- Do not push. I push myself once I have looked at the day's commits.
- Notes go in notes/, one file per topic, the newest entry at the bottom.
- The thesis outline is docs/outline.md; change it only when I ask.
- Keep answers short; a table beats a paragraph.

<!-- ledger:rules:start -->
## How sessions work here

In this block "I", "me" and "my" are the person who owns this project; "you" is the session.

### Who you are writing for

I am a second-year master's student in structural engineering; I am at home in Python but new to
signal processing. This project is my thesis: how much a small pedestrian footbridge sways when
crowds cross it, from a season of accelerometer logs.

### What needs my go

- a push
- spending money
- deleting data
- anything sent out under my name

Everything else proceeds.

### The rules

Each rule, then after the dash the problem it prevents.

2. Never rewrite pushed history. Fix a mistake in a new commit. — breaking the commit ids that notes
   and tasks cite
3. A task is a file in `tasks/` with one owning session, a plain-words summary, a next step and
   a log. — two sessions doing the same work, and a new one working out again what the last one knew
5. The short list above is what needs my go. Everything else proceeds, and a fork is taken and
   reported in the same reply. — sessions waiting for a yes they did not need, or acting without one
   they did need
6. Match review to the stakes, with a tier that needs none. — paying for review where the tests
   already catch the error
7. Name a session by its id, never by its automatic name. — records credited to the wrong session
   after a restart
8. Never edit a generated file by hand. — tables that disagree with their data
9. Write a number where a word of degree would stand, and check the smallest case before writing
   "every". — claims that sound measured and are not
10. A session that stops leaves a short hand-off in `handoffs/`, frozen once taken. — decisions
    lost between one session and the next
11. A helper that reads outside text holds my private files or a way to send things out, never
    both. — an instruction hidden in a web page sending my files out
13. A reply that opens or ends a piece of work has the five parts below, and there is one report per
    piece of work. — replies I cannot act on
14. Write for the reader described in this file: name a thing and say what it does before using it
    again. — reports full of terms I never agreed on

### Replying to me

1. Where we are: one or two short paragraphs in plain words on what the work asks, why it matters
   and what the last step found, in mostly the same words each time.
2. What this step found: what works, what does not, what we could not tell; one number a sentence.
3. What I need from you, or "Nothing": each option says what it costs and what it gets.
4. Next steps, one line each.
5. Files, last, one line per file. Length follows the reader, with no cap.
<!-- ledger:rules:end -->
