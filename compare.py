"""Compare freshness policies over the same single-node CSV."""

import argparse
import csv
from pathlib import Path

from sentinel import Monitor, replay


def summarize(node: Monitor) -> tuple[int | None, int, int, int]:
    """Return first stale time, count of gaps, observed stale seconds and disconnects."""
    first = None
    gaps = duration = disconnects = 0
    for i, event in enumerate(node.history):
        if event.state == "OFFLINE":
            disconnects += 1
        elif event.state == "STALE":
            if first is None:
                first = event.at
            gaps += 1
            end = node.history[i + 1].at if i + 1 < len(node.history) else node.now
            duration += end - event.at
    return first, gaps, duration, disconnects


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("timeouts", type=int, nargs="+", help="expiry thresholds in seconds")
    args = parser.parse_args()
    rows = []
    try:
        with args.trace.open(encoding="utf-8-sig", newline="") as source:
            for seconds in args.timeouts:
                source.seek(0)
                node, ignored = replay(source, seconds)
                first, gaps, duration, disconnects = summarize(node)
                onset = "-" if first is None else str(first)
                rows.append(f"{seconds:>9} {onset:>13} {gaps:>4} {duration:>7} "
                            f"{disconnects:>11} {ignored:>7}")
    except (OSError, ValueError, csv.Error) as error:
        parser.error(str(error))
    print("timeout_s first_stale_s gaps stale_s disconnects ignored")
    print(*rows, sep="\n")


if __name__ == "__main__":
    main()
