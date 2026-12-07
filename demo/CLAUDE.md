# Do street trees cool a city block?

My master's thesis: do blocks with more street-tree canopy have cooler summer afternoons, and by how much?
It uses the city's two open sources, its network of about 200 small temperature sensors and its inventory
of street trees, and ends in a methods note that a city planner can read in one sitting.

<!-- ledger:rules:start -->
## How sessions work here

In this block "I", "me" and "my" are the person who owns this project; "you" is the session.

### Who you are writing for

I am a master's student in urban planning. I know regression at the level of one course and nothing
about sensor hardware, so name an instrument or a method and say what it does before you use it.

### What needs my go

- a push
- spending money
- deleting data
- anything sent out under my name

Everything else proceeds.

### The rules

Each rule, then after the dash the problem it prevents.

1. Stage files by explicit path, never `git add -A`. — committing another session's
   half-finished work
2. Never rewrite pushed history. Fix a mistake in a new commit. — breaking the commit ids that notes
   and tasks cite
3. A task is a file in `tasks/` with one owning session, a plain-words summary, a next step and
   a log. — two sessions doing the same work, and a new one working out again what the last one knew
4. End a piece of work with the three lines. — reading whole conversations to find what waits for me
5. The short list above is what needs my go. Everything else proceeds, and a fork is taken and
   reported in the same reply. — sessions waiting for a yes they did not need, or acting without one
   they did need
6. Match review to the stakes, with a tier that needs none. — paying for review where the tests
   already catch the error
   The tiers: none, one cheap pass, one critic, a full round. The critic helper does the reviewing.
7. Name a session by its id, never by its automatic name. — records credited to the wrong session
   after a restart
8. Never edit a generated file by hand. — tables that disagree with their data
9. Write a number where a word of degree would stand, and check the smallest case before writing
   "every". — claims that sound measured and are not
10. A session that stops leaves a short hand-off in `handoffs/`, frozen once taken, and offers
    one at its next pause once its context passes 400k tokens (`/context` shows it, as
    does the dashboard's card when I let it read Claude Code's files), before Claude Code summarizes
    it. — decisions lost between one session and the next, or in Claude Code's summary
11. A helper that reads outside text never holds both the contents of my private files and a way to
    send things out. — an instruction hidden in a web page sending my files out
    The researcher and the verifier helpers hold web tools and no file tools; you write their notes.
12. An idea is one file in `ideas/` for life, with dated outcomes and a "revisit if" when it is
    set aside. — trying a dead idea again blind, and losing negative results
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

### The three lines

They close a reply that ends a piece of work, after the files; the brief at your start gives your
short id. Write them as the reply's last lines, flush left and outside any code block: the fence
below only sets the example off. The task is `T<n>` or `—`; the state `running`, `waiting` or
`returned`; the question's type `decision`, `review` or `fyi`. Leave out `expect_by` and
`waiting_on:` when there is no time and nobody to wait on, and the `ASK` line when you ask nothing.

```
STATUS · <your short id> · T12 · waiting · expect_by 17:00 · waiting_on: me
→ results/summer-counts.csv
ASK: decision — Start with the summer months? rec: yes, they hold the most records
```
<!-- ledger:rules:end -->
