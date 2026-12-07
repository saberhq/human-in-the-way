"""Write the amplitude spectrum of one column of a log into results/, as CSV."""
import math
import os
import sys

from load_logs import read_log

RATE = 50.0  # samples per second


def spectrum(values, rate=RATE):
    """(frequency in Hz, amplitude in m/s²) up to half the sampling rate, by a plain discrete Fourier sum."""
    n = len(values)
    mean = sum(values) / n
    out = []
    for k in range(n // 2 + 1):
        re = sum((v - mean) * math.cos(2 * math.pi * k * i / n) for i, v in enumerate(values))
        im = sum((v - mean) * math.sin(2 * math.pi * k * i / n) for i, v in enumerate(values))
        out.append((k * rate / n, 2 * math.hypot(re, im) / n))
    return out


if __name__ == "__main__":
    source, column = sys.argv[1], sys.argv[2]
    os.makedirs("results", exist_ok=True)
    target = os.path.join("results", "spectrum_%s.csv" % column)
    with open(target, "w", encoding="utf-8") as handle:
        handle.write("frequency_hz,amplitude\n")
        for frequency, amplitude in spectrum(read_log(source)[column]):
            handle.write("%.3f,%.5f\n" % (frequency, amplitude))
    print("wrote %s" % target)
