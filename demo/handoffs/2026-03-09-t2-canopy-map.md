# Hand-off for T2: the canopy map

Taken by session c47e9a13 on 2026-03-12.

## The thread in plain words

T2 turns the city's tree inventory into one number per block: the share of the block that sits under a
crown. The method is settled and checked by hand on 10 blocks; it has run on the central district's 230
blocks, and the other 1,610 blocks are still to do.

## Start here

Read tasks/T2.md, then the decisions below. The shares so far are in `data/canopy/central.csv`.

## Current state

- All 41,260 trees of the inventory are read. 112 have no crown width and take their street's median,
  6 m.
- Crowns are drawn as circles of the listed width; where two overlap, the ground is counted once.
- 230 of the 1,840 blocks are done. On the 10 checked by hand against the city's photo viewer, the share
  came within 3 points of a count by eye.

## Decisions

- Street trees only: parks and back yards are not in the inventory, and the write-up will say so.
- A block's area is its outline on the city's block map, pavement included.
- Each block keeps its area beside its share, because the fit will weigh blocks by area
  ([[block-size-normalisation]]).

## Next steps

1. Run the same steps on the other 1,610 blocks.
2. List the blocks with no tree at all, and keep them as zero rather than missing.
3. Write the method and the spread of shares into docs/canopy-by-block.md.

## Pointers

- tasks/T2.md: the task, its goal and its log.
- `scripts/canopy.py`: the circles, the overlaps and the shares.
