<!-- template: the rules block. Remove this comment before you write the block.
Which rule needs which piece. A rule whose piece is off is left out, and the rest keep their numbers.
  rules 1, 2    git: the project is a git repository
  rules 3, 10   tasks
  rule 4        reporting, once the kit is turned on here; never at the first setup
  rule 12       ideas
  rule 15       two_repos
  rules 6, 11   no piece; with roles on, each gains one line that points at the helpers
  the rest      no piece
The section "The three lines" needs reporting too.
A rule the person strikes is left out with its lines.
-->
<!-- ledger:rules:start -->
## How sessions work here

In this block "I", "me" and "my" are the person who owns this project; "you" is the session.

### Who you are writing for

{{reader}}

### What needs my go

{{gates}}

Everything else proceeds.

### The rules

Each rule, then after the dash the problem it prevents.

{{#git}}
1. Stage files by explicit path, never `git add -A`. — committing another session's
   half-finished work
2. Never rewrite pushed history. Fix a mistake in a new commit. — breaking the commit ids that notes
   and tasks cite
{{/git}}
{{#tasks}}
3. A task is a file in `{{tasks}}/` with one owning session, a plain-words summary, a next step and
   a log. — two sessions doing the same work, and a new one working out again what the last one knew
{{/tasks}}
{{#reporting}}
4. End a piece of work with the three lines. — reading whole conversations to find what waits for me
{{/reporting}}
5. The short list above is what needs my go. Everything else proceeds, and a fork is taken and
   reported in the same reply. — sessions waiting for a yes they did not need, or acting without one
   they did need
6. Match review to the stakes, with a tier that needs none. — paying for review where the tests
   already catch the error
{{#roles}}
   The tiers: none, one cheap pass, one critic, a full round. The critic helper does the reviewing.
{{/roles}}
7. Name a session by its id, never by its automatic name. — records credited to the wrong session
   after a restart
8. Never edit a generated file by hand. — tables that disagree with their data
9. Write a number where a word of degree would stand, and check the smallest case before writing
   "every". — claims that sound measured and are not
{{#tasks}}
10. A session that stops leaves a short hand-off in `{{handoffs}}/`, frozen once taken, and offers
    one at its next pause once its context passes {{handoff_at}} tokens (`/context` shows it, as
    does the dashboard's card when I let it read Claude Code's files), before Claude Code summarizes
    it. — decisions lost between one session and the next, or in Claude Code's summary
{{/tasks}}
11. A helper that reads outside text never holds both the contents of my private files and a way to
    send things out. — an instruction hidden in a web page sending my files out
{{#roles}}
    The researcher and the verifier helpers hold web tools and no file tools; you write their notes.
{{/roles}}
{{#ideas}}
12. An idea is one file in `{{ideas}}/` for life, with dated outcomes and a "revisit if" when it is
    set aside. — trying a dead idea again blind, and losing negative results
{{/ideas}}
13. A reply that opens or ends a piece of work has the five parts below, and there is one report per
    piece of work. — replies I cannot act on
14. Write for the reader described in this file: name a thing and say what it does before using it
    again. — reports full of terms I never agreed on
{{#two_repos}}
15. With two repositories: public text says what the code does, and the why stays private, in
    `{{private}}/`. — reasons I meant to keep private ending up in public text
{{/two_repos}}

### Replying to me

1. Where we are: one or two short paragraphs in plain words on what the work asks, why it matters
   and what the last step found, in mostly the same words each time.
2. What this step found: what works, what does not, what we could not tell; one number a sentence.
3. What I need from you, or "Nothing": each option says what it costs and what it gets.
4. Next steps, one line each.
5. Files, last, one line per file. Length follows the reader, with no cap.
{{#reporting}}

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
{{/reporting}}
<!-- ledger:rules:end -->
