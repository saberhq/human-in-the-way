---
status: testing
proposed_by: me
opened: 2026-03-03
tasks: [T5]
---

# Trees cool afternoons more than nights

## Claim

A crown cools the street mostly by shading it, so its effect should be largest in the afternoon. At night
the same crown holds the day's heat under it, so a leafy block may cool down less after midnight than an
open one. If so, the number T5 measures is an afternoon number and should be reported as one.

## How we would test it

Fit T5's model twice on the same sensors: once on the hours from 13:00 to 17:00 and once on the hours from
00:00 to 04:00. The claim holds if the afternoon slope is at least twice the night slope. The review in
[[urban-heat-review]] reports a night effect of a third of the day's or less.

## Outcome

- 2026-03-12 · The first fit on afternoons is in; the same fit on the hours after midnight is next.
