# How much a small footbridge sways

A master's thesis in structural engineering. Three accelerometers on the deck of a short pedestrian
bridge log vertical acceleration at 50 samples a second; the thesis asks how much the deck moves when
crowds cross it, and how that compares with the design guidance.

- `src/load_logs.py` reads the logger's CSV export.
- `src/peaks.py` finds the peaks of a stretch of log and the time between them.
- `src/spectrum.py` writes the spectrum of a stretch of log into `results/`, as CSV.
- `data/footbridge_sample.csv` is a short stretch of log, small enough to keep in the repository.
- `notes/` holds my notes, one file per topic; `docs/outline.md` is the thesis outline; `TODO.md` is
  my to-do list.

Everything runs on Python 3.9 or later with the standard library:

    python3 src/peaks.py data/footbridge_sample.csv
    python3 src/spectrum.py data/footbridge_sample.csv midspan_z
