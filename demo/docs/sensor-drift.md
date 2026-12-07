# Drift, gaps and sun: the cleaning rules

Cheap sensors go wrong in a few known ways. This page holds one written rule for each, numbered, with
what each rule removed. It belongs to T3, and every rule is written here before it is run.

## 1. What can go wrong

- Drift: a sensor's reading wanders slowly away from the truth over weeks, as its parts age.
- Gaps: a sensor stops reporting for hours or days, after a power cut or a lost connection.
- Sun: a shield in direct afternoon sun warms up and passes that heat to the thermometer inside.
- Height: a sensor near the pavement sits in warmer air than one on a lamp-post arm.

## 2. Drift

For each sensor and each night, take the lowest hourly reading between 00:00 and 06:00: the nightly
minimum. At that hour the sun is down and the air is most even across the city, so neighbours should
agree. Subtract the mean nightly minimum of the sensor's three nearest neighbours. If that difference
moves by more than 0.8 °C over any 30 days, flag the sensor from the night the move starts, and drop its
readings from then on.

Three neighbours, not one, so that a neighbour that is itself drifting is outvoted. 0.8 °C is above the
0.5 °C drift seen in the bench test of reading/2026-03-07-low-cost-sensor-bias.md, and a real change in a
block, such as a new building, takes longer than 30 days to show.

Tried on the 46 sensors of the central district in July, it flagged 2: N-031 and N-118. It has not been
run on all 151 kept sensors yet (A3).

## 3. Gaps

An afternoon (13:00 to 17:00) counts only when at least 4 of its 5 hourly readings are there, and a night
(00:00 to 06:00) only when at least 5 of its 7. A sensor with fewer than 20 usable July afternoons is left
out of the fit: in July that is 3 sensors.

## 4. Sun on the mount

Nine of the 32 kept wall sensors face south. On clear afternoons they read up to 2.1 °C above their shaded
neighbours within 200 m; on cloudy afternoons they agree within 0.3 °C. A7 asks whether to drop them or
keep them with a correction fitted from their shaded neighbours. Dropping is the recommendation: a
correction fitted from the neighbours would lean on the very effect the project measures.

## 5. Mounting height

Kept on 2026-03-11 ([[sensor-height-bias]]): on summer afternoons, 0.4 °C is subtracted from every reading
of the 42 kept sensors mounted below 3 m. Nights are left as they are, because the pairs showed no gap
after dark.

## 6. What each rule removed

| rule | sensors affected in July | what happens to them |
|---|---:|---|
| 2, drift | 2 of the 46 tried | readings dropped from the night the move starts |
| 3, gaps | 3 | left out of the fit |
| 4, sun | 9 | waiting on A7 |
| 5, height | 42 | 0.4 °C subtracted on afternoons |
