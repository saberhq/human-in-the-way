# Hand-off for T1: chart list file

## The thread in plain words

T1 starts the record of chart sources for the thesis on how harbour-name spellings drifted on printed
sea charts, 1700 to 1900. The file listing every chart now exists at the project's root, with a header
line and no chart rows yet.

## Start here

`chart-list.csv`

## Current state

- Done: `chart-list.csv` holds one line, `chart,year,harbour,spelling`.
- Done: question A1 (the file's name) is closed.
- Not done: the two entries in `sources.md` are not in `chart-list.csv`.
- Not committed: `chart-list.csv` is untracked in git.

## Decisions

- The file is named `chart-list.csv`: the person's answer to A1, chosen over the recommended `charts.csv`.
- Header line only: that is what the person asked for in this session.

## Next steps

1. Add the two `sources.md` entries (Plymouth Sound, 1838 and 1872) as rows in `chart-list.csv`.

## Pointers

- `private/tasks/T1.md`: the task and its log.
- `chart-list.csv`: the chart list.
- `sources.md`: the two chart entries recorded so far.
- A1: closed.
