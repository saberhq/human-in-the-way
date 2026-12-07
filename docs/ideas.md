# Ideas and reading notes

## What it is for

Ideas that live in conversations get tried twice: a dead idea comes back with nobody remembering why it failed, and
a negative result is lost. One file per idea, kept for the idea's whole life, holds the claim, how to test it and
every dated outcome. Reading notes keep what a source says, with its quotes, beside what it means for the project.

## What it adds

In the folders you choose (by default `ideas/` and `reading/`): a `README.md` and a `TEMPLATE.md` in each. When setup
finds a list of ideas, it offers once to copy each item into an idea file of its own; the list stays as it is. The
dashboard's Docs view lists each `README.md` last in its folder, never the template.

- **An idea** is `ideas/<slug>.md`, the slug in lower-case letters, digits and single hyphens. Its front matter
  holds `status`, `proposed_by`, `opened` and `tasks`. `status` is one of six words: `raw`, `testing`, `kept`,
  `parked`, `killed`, `merged` (with `merged_into: <slug>`). `proposed_by` is `me` or `agent`; it is left empty in
  the template on purpose, and the check fails until someone fills it.
- Its sections are `## Claim`, `## How we would test it`, `## Outcome` (one dated entry per result) and, once the
  idea is `killed` or `parked`, `## Revisit if`: when it deserves another try.
- **A reading note** is `reading/YYYY-MM-DD-<slug>.md`: what the source says, what it means for the project, and
  `checked: yes` or `no` for whether its quotes were checked against the source.
- Any file links to an idea as `[[slug]]`, or as a code span that holds only its slug; the [dashboard](dashboard.md)
  turns each into a link.

## A day with it

Your project studies street trees and summer heat. A session proposes that below about 15 % canopy a block shows
no measurable cooling, and writes `ideas/canopy-threshold.md` with `proposed_by: agent` and `status: raw`. T5 then
tests it on 40 blocks. The result goes under `## Outcome` as a dated line, the status becomes `killed`, and
`## Revisit if` says: when readings from more blocks under 15 % exist. A month later, when another session suggests
the same threshold, it finds the file and reads why it failed.

## What it cannot do

- It keeps ideas; it does not judge them. A status is what a session or you wrote.
- `proposed_by` records who wrote the idea down. It is not checked against anything.
- An idea file is never deleted by the kit, so the folder only grows. A dead idea is `killed`, with its reasons.
- A reading note's `checked: yes` is a claim in the file. The kit does not open the source.

## How to remove it

Ask a session to remove the ideas piece. No idea and no reading note is ever deleted. A `README.md` or
`TEMPLATE.md` goes only while it is byte for byte the kit's template as setup wrote it, and a folder only when
setup recorded it and it is empty. Rule 12 leaves the rules block when the session writes the block again.
