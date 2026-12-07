---
status: testing
proposed_by: agent
opened: 2026-03-09
tasks: [T6]
---

# Watered lawns cool a block as much as its trees do

## Claim

A watered lawn cools the air above it as the water evaporates, and the leafy blocks are often the ones
with lawns. Part of what looks like a tree effect may then be a lawn effect. This idea took in
[[paved-share-instead]], since the share that is paved and the share that is watered lawn are two sides of
one measure.

## How we would test it

Add the share of each block that is watered lawn to T5's model, on the blocks that the parks department's
watering map covers. If the canopy slope falls by more than a third, the lawns carry much of it; if it
stays within its interval, the trees do.

## Outcome

- 2026-03-12 · The parks department's watering map covers 61 % of the blocks; the check runs on those first.
