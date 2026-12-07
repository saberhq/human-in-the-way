# A first fit of temperature against canopy

The first estimate of the project's main number: how much cooler a block's summer afternoons are for
every ten points of canopy share. It belongs to T5, and it is a first look, on July alone.

## What was fit

For each sensor, the mean air temperature over July's afternoons, 13:00 to 17:00, after the gap and
height rules of docs/sensor-drift.md. Against it, the canopy share of the sensor's block, from
docs/canopy-by-block.md. The model is a weighted linear regression: it draws the straight line that best
fits the points, and each point counts in proportion to its block's area.

142 sensors are in it. Of the 151 kept, 6 stand within 5 m of a block's edge and wait for T4's rule, and
3 had fewer than 20 usable July afternoons.

## The result

| term | estimate | 95 % interval |
|---|---:|---|
| July afternoon at 0 % canopy | 31.4 °C | 31.0 to 31.8 °C |
| change for every 10 points of canopy share | −0.9 °C | −1.2 to −0.6 °C |
| sensors | 142 | |
| share of the spread between sensors the line explains | 31 % | |

So a block with 30 % canopy has July afternoons about 2.7 °C cooler than a bare one, with the caveats
below. The review in [[urban-heat-review]] gives 0.5 to 1.5 °C per ten points; this sits inside it.

## Figure 2: what the line leaves over

Figure 1, the plain scatter of afternoon temperature against canopy share, is drawn for the methods note
(T7). Figure 2 shows each sensor's residual, its reading minus the line's value at its canopy share,
against canopy share from 0 to 70 %, with a grey line at zero and ticks every half degree.

![Figure 2: residual against canopy share; the nine south-facing wall sensors in orange](img/first-fit-residuals.png)

The 133 blue points all lie within 0.8 °C of zero, with no curve: a straight line will do for now. The
nine orange points are the south-facing wall sensors of A7, which sit 0.6 to 1.8 °C above the line. A6 asked for a look at this figure before going on; the answer was to go on and report the fit
without the nine as well.

## What it does not say yet

- July only: the other months wait on T1 (A2).
- No wind and no river: T6 adds both.
- Afternoons only: the nights are [[night-cooling-differs]].
- The nine wall sensors are still in: the refit without them is next.
