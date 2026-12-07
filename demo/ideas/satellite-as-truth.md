---
status: killed
proposed_by: agent
opened: 2026-03-05
tasks: [T8]
---

# Satellite surface temperature can replace the sensors

## Claim

A satellite image gives a temperature for every block, the 1,709 blocks without a sensor included. If it
ranks blocks the way the sensors do, it could fill in the map where the network has no sensor.

## How we would test it

For the 131 blocks that hold a sensor, compare the satellite's afternoon surface temperature with the
sensor's air temperature, by rank, over every pair of blocks. Agreement on 80 % of pairs or more would
make it usable; 50 % is what a coin would give.

## Outcome

- 2026-03-08 · Surface and air temperature agree in rank on only 58 % of block pairs.
- 2026-03-11 · Killed: a roof in the sun is 20 °C hotter than the air above the street beside it.

## Revisit if

A satellite product of air temperature at street level appears.
