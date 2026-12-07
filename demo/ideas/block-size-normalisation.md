---
status: kept
proposed_by: me
opened: 2026-03-06
tasks: [T4]
---

# Canopy share should be weighted by block area

## Claim

A block of 0.2 ha with one large tree can reach 60 % canopy, while a block of 4 ha needs hundreds of trees
for the same share. Counted one sensor one vote, the small blocks would steer the fit far beyond the area
they cover. Weighting each block by its area gives each hectare of the city the same say.

## How we would test it

Fit T5's model with and without the weight, and count how much of the unweighted fit the smallest blocks
carry. If a few small blocks carry a large part of it, the weight stays.

## Outcome

- 2026-03-09 · Kept: without the weight, 12 very small blocks carry a tenth of the fit.
