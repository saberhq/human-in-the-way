---
id: T12
title: "Cool the north wing: a first plan"
status: open
priority: p1
hold:
opened: 2026-03-01
retired:
---
# Cool the north wing: a first plan

The north wing runs 3 °C warmer than the south at night. This task finds out why and whether shading the roof
is enough; it builds on T3 and waits on A7.

## In plain words

The sensors say the north wing stays hot after dark. We think the roof stores the day's heat; [[canopy-threshold]]
says the trees cut it by half. See `notes/plan.md` for the plan.

## Goal

- Find the cause.
- Cost *two* fixes, **with** numbers.

## Next step

1. Pull last week's readings (`hitw pick <id>`).
2. Plot them against the south wing.
   - by hour
   - by floor

## Log

- **2026-03-11 — sensor download fixed** (`a1b2c3d4`)
- **2026-03-12** the plot is in figures/heat.png, ![heat](figures/heat.png)
