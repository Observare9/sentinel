"""Put the five Pi polls beside a simulated frozen reading."""

import math
from pathlib import Path
from typing import NamedTuple

from sentinel import Monitor, csv_rows

CAPTURE = Path(__file__).with_name("evidence") / "pi.csv"


class Poll(NamedTuple):
    poll_s: int
    reading_s: int
    temperature_f: float
    humidity_pct: float
    collector: int
    usb: int


def load_polls(path=CAPTURE):
    try:
        return _read_polls(path)
    except ValueError as exc:
        raise ValueError(f"{path.name}: {exc}") from exc


def _read_polls(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = csv_rows(stream)
        if next(rows, (0, None))[1] != list(Poll._fields):
            raise ValueError("wrong capture columns")
        polls = []
        for i, row in rows:
            try:
                at, stamp, temp, rh, collector, usb = row
                p = Poll(int(at), int(stamp), float(temp), float(rh), int(collector), int(usb))
            except ValueError as exc:
                raise ValueError(f"line {i}: invalid poll ({exc})") from exc
            if not (0 <= p.reading_s <= p.poll_s and 0 <= p.humidity_pct <= 100
                    and math.isfinite(p.temperature_f) and p.collector == p.usb == 1):
                raise ValueError(f"row {i} is outside the healthy-capture format")
            if polls and p.poll_s <= polls[-1].poll_s:
                raise ValueError(f"row {i} is out of poll order")
            polls.append(p)
    if not polls or polls[0].reading_s != 0:
        raise ValueError("use the first reading as time zero")
    return polls


def freeze(polls):
    """Hold the first measurement. Poll times and status flags stay as recorded."""
    first = polls[0]
    return [p._replace(reading_s=first.reading_s, temperature_f=first.temperature_f,
                       humidity_pct=first.humidity_pct) for p in polls]


def run(polls, timeout=90):
    # Session start is a replay convention. The capture has no MQTT session events.
    monitor = Monitor(timeout)
    monitor.observe(0, "online")
    points = []
    for p in polls:
        monitor.observe(p.poll_s, "sample", p.reading_s, (p.temperature_f - 32) / 1.8)
        points.append(dict(at=p.poll_s, stamp=p.reading_s, age=p.poll_s - p.reading_s,
                           state=monitor.state, temp=p.temperature_f, rh=p.humidity_pct))
    return monitor, points


def evaluate(polls, timeout=90):
    return run(polls, timeout)[1]


if __name__ == "__main__":
    try:
        data = load_polls()
    except (OSError, ValueError) as exc:
        raise SystemExit(str(exc)) from None
    print("90 s expiry     Pi capture            Frozen replay")
    print("poll_s          age_s  state          age_s  state")
    for actual, held in zip(evaluate(data), evaluate(freeze(data))):
        print(f"{actual['at']:6}          {actual['age']:5}  {actual['state']:<8}"
              f"       {held['age']:5}  {held['state']}")
