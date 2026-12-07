"""Read the logger's CSV export into columns of floats."""
import csv
import sys


def read_log(path):
    """{column name: [values]} for one export file."""
    with open(path, newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    if not rows:
        return {}
    return {name: [float(row[name]) for row in rows] for name in rows[0]}


if __name__ == "__main__":
    columns = read_log(sys.argv[1])
    for name, values in columns.items():
        print("%-10s %d values, from %.4f to %.4f" % (name, len(values), min(values), max(values)))
