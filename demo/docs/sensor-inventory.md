# The sensors: what each one is and where it sits

The city's open network lists 212 sensors. This page says what kind each one is, where it is mounted, and
which 151 are kept. It belongs to T1; the rules that clean the readings are in docs/sensor-drift.md.

## What a sensor is

Each one is a small electronic thermometer inside a white plastic shield with slats, a radiation shield:
it keeps direct sun off the thermometer while letting air through. It reports the air temperature once an
hour to the city's open data portal. The city gives its accuracy as 0.3 °C either way when new.

## Where they sit

| mount | listed | under 60 % of hours | kept | height above the pavement |
|---|---:|---:|---:|---|
| lamp post, on an arm | 148 | 39 | 109 | 3.5 to 4.5 m |
| building wall | 43 | 11 | 32 | 2.2 to 3.0 m |
| bus shelter roof | 21 | 11 | 10 | 2.6 to 2.8 m |
| all | 212 | 61 | 151 | |

Of the 32 kept wall sensors, 9 face south and catch the afternoon sun (A7, under T3). The 42 kept sensors
below 3 m read warmer than those above, which is why the cleaning rules correct for height
([[sensor-height-bias]]).

## The 61 dropped sensors

The network's list gives, for each sensor, the share of last year's hours it reported. 61 reported fewer
than 60 %, and on A1 they were dropped. They are listed here, as the answer to A1 asked, in case the gaps
question ([[citizen-sensors]]) wants them back. Their ids, as the network gives them:

```
N-002 N-004 N-007 N-008 N-015 N-017 N-022 N-024 N-028 N-034 N-035
N-038 N-044 N-046 N-047 N-048 N-057 N-061 N-068 N-076 N-077 N-080
N-083 N-084 N-086 N-087 N-088 N-089 N-093 N-096 N-097 N-100 N-105
N-106 N-109 N-110 N-112 N-114 N-121 N-126 N-127 N-129 N-131 N-141
N-145 N-160 N-161 N-163 N-164 N-165 N-172 N-173 N-174 N-179 N-180
N-193 N-199 N-202 N-207 N-208 N-211
```

## How the 151 are spread

- 46 stand in the central district and 105 outside it.
- They stand in 131 of the city's 1,840 blocks: 114 blocks hold one sensor, 14 hold two and 3 hold three.
- 24 stand within 300 m of the river, which matters for T6.
- 6 stand within 5 m of a block's edge; T4 decides which block each belongs to.

## Where the files are

- `data/raw/network-list.csv`: the network's list as downloaded on 2026-03-05, one line per sensor.
- `data/raw/sensors/`: the readings, filled by T1.
