---
checked: no
---

# Bias in low-cost air temperature sensors

A made-up source, for the demo. It stands for a bench test of 24 low-cost sensors set beside one
reference station for one summer.

## What the source says

- On sun: "In direct afternoon sun, an unshaded housing read up to 2.5 °C above the reference; in shade
  the gap stayed under 0.3 °C." (results, first table)
- On drift: "Three of the 24 sensors drifted by 0.5 °C or more within a month, always upward." (results,
  second table)
- On height: "Moved from 4 m to 2 m above the pavement, the same sensor read 0.3 to 0.6 °C warmer on
  clear afternoons." (discussion)

## What it means for the project

- The sun finding matches the nine south-facing wall sensors of T3, which read up to 2.1 °C high (A7).
- The drift rule in docs/sensor-drift.md flags a move of 0.8 °C over 30 days: above the 0.5 °C the bench
  saw, so it should catch only real faults.
- The height finding agrees with [[sensor-height-bias]].
- The quotes are not checked against the source yet, so nothing here is cited in the methods note (T7).
