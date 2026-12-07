"""Find the peaks of one column of a log, and the mean time between them."""
import sys

from load_logs import read_log


def peaks(times, values, floor=0.05):
    """The (time, value) of every local maximum above `floor`, in m/s²."""
    found = []
    for i in range(1, len(values) - 1):
        if values[i] > floor and values[i - 1] < values[i] >= values[i + 1]:
            found.append((times[i], values[i]))
    return found


def mean_period(found):
    """The mean time between successive peaks, in seconds; None with fewer than two."""
    if len(found) < 2:
        return None
    gaps = [b[0] - a[0] for a, b in zip(found, found[1:])]
    return sum(gaps) / len(gaps)


if __name__ == "__main__":
    log = read_log(sys.argv[1])
    column = sys.argv[2] if len(sys.argv) > 2 else "midspan_z"
    found = peaks(log["time_s"], log[column])
    period = mean_period(found)
    print("%d peaks in %s" % (len(found), column))
    if period:
        print("mean period %.3f s, about %.2f Hz" % (period, 1 / period))
