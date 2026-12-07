---
status: parked
proposed_by: agent
opened: 2026-03-08
tasks: [T1]
---

# Residents' own weather stations can fill the gaps

## Claim

Some residents run their own weather stations and publish the readings, and some stand in blocks the
city's network misses. They could fill the blocks without a sensor, and stand in for the 61 sensors that
T1 dropped.

## How we would test it

Collect the stations that publish openly, compare each with the nearest city sensor over July, and keep
those that agree within 0.5 °C on cloudy afternoons. Each needs its mounting height, or
[[sensor-height-bias]] cannot be corrected.

## Outcome

- 2026-03-09 · Parked: 23 stations publish openly, and none says how it is mounted.

## Revisit if

The residents' network publishes how each station is mounted.
