# Canopy share by block

A block's canopy share is the part of its area, in percent, that sits under a street tree's crown. This
page says how it was computed for each of the city's 1,840 blocks, and what it leaves out. It belongs to
T2; T4 joins it to the sensors and T5 fits against it.

## How it was computed

1. Read the city's tree inventory: 41,260 street trees, each with a position and a crown width.
2. Draw each crown as a circle of its listed width. 112 trees have no width and take their street's
   median, 6 m.
3. Lay the circles over the city's block map, and count the ground under two crowns once.
4. Divide the ground under crowns by the block's whole area, pavement included.

## What came out

| canopy share | blocks |
|---|---:|
| no tree at all | 37 |
| above 0 and under 5 % | 268 |
| 5 to 15 % | 571 |
| 15 to 25 % | 498 |
| 25 to 40 % | 344 |
| 40 % or more | 122 |
| all | 1,840 |

The median block has 17 % canopy, and the leafiest has 68 %. The 131 blocks that hold a sensor have a
median of 19 %, close enough to the city's that the sensors do not sit only on leafy streets.

The 37 blocks with no tree in the inventory are kept as zero, not dropped (A5): most are rail yards, the
port and two new housing estates, which are real places people walk, not missing data.

876 blocks, almost half, sit below 15 %. If [[canopy-threshold]] holds, those blocks would show no
cooling at all, which is why the idea is worth a test once T5 has a clean fit.

## Block sizes

Blocks range from 0.1 to 9.6 ha, with a median of 1.3 ha. 12 blocks are under 0.3 ha; without a weight by
area they would carry a tenth of the fit, so the fit weighs each block by its area
([[block-size-normalisation]]).

## What it leaves out

- Trees in parks and back yards: the inventory lists street trees only.
- Crown shape: every crown is a circle, which overstates narrow trees.
- Species: the inventory names it for only 54 % of trees ([[species-matters]]).
