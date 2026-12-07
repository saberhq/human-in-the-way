# Hand-off for T1: the year's download

## The thread in plain words

T1 fetches a year of hourly readings for the sensors we keep. The list is settled: 151 of the 212 sensors
are kept (A1). The download is planned but not run, because the question of how much to fetch first, A2,
is still open.

## Start here

Read A2 and its answer, then tasks/T1.md.

## Current state

- 151 sensors kept; the 61 that reported fewer than 60 % of last year's hours are dropped and listed in
  docs/sensor-inventory.md.
- July is already in, from the portal's ready-made file.
- The request service gives 90 days per request, so a year is five requests per sensor: 755 requests in
  all. At one request a second, the service's limit, a run takes about 13 minutes.

## Decisions

- The 61 are dropped, and their list is kept for the gaps question (the answer to A1).
- Requests go one a second, never in parallel.

## Next steps

1. When A2 is answered, run `scripts/fetch_readings.py` for the months it names.
2. Count each sensor's share of hours present and write it into docs/sensor-inventory.md.
3. Tell T3 that the new months are in.

## Pointers

- tasks/T1.md: the task, its goal and its log.
- [[citizen-sensors]]: the parked idea that might bring the 61 back.
