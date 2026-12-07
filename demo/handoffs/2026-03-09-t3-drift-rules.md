# Hand-off for T3: the drift rules

Taken by session 3f9a1c2e on 2026-03-12.

## The thread in plain words

T3 decides which sensor readings to trust. The gap rule is written and the height correction is
proposed; the drift rule, for sensors that slowly wander off, is only an idea so far, and it is the next
thing to write.

## Start here

Read tasks/T3.md, then docs/sensor-drift.md, where the gap rule is section 3.

## Current state

- Gap rule: an afternoon (13:00 to 17:00) counts only when at least 4 of its 5 hourly readings are there.
- Height: on 38 pairs of sensors on one street, the higher one reads 0.4 °C cooler
  ([[sensor-height-bias]]). Whether it becomes a correction is not decided yet.
- Drift: the plan is to watch each sensor's lowest night reading against its nearest neighbours, because
  at night the sun is down and the air is most even across the city. No threshold and no window yet.

## Decisions

- Readings that fail a rule are dropped, never filled in by guesswork.
- Each rule is written in docs/sensor-drift.md before it is run, with the number of sensors it affects.

## Next steps

1. Write the drift rule with a threshold and a window, as section 2 of docs/sensor-drift.md.
2. Try it on the 46 sensors of the central district first.
3. Ask before running it on all the kept sensors.

## Pointers

- tasks/T3.md: the task, its goal and its log.
- reading/2026-03-07-low-cost-sensor-bias.md: a bench test of the same faults.
