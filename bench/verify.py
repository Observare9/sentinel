"""Check the host simulator's JSON lines against the first part of demo.csv."""

import csv
import json
import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sentinel import HEADER, Monitor


def unique_fields(pairs):
    row = dict(pairs)
    if len(row) != len(pairs):
        raise ValueError("duplicate JSON field")
    return row


def check(events):
    if len(events) != 25:
        raise ValueError("expected 25 messages")
    base = {"boot", "session", "seq", "event", "uptime_ms", "source"}
    prev = (-1, -1)
    seq = 0
    sample_sequences = (1, 2, 3, 3, 4)
    samples = []
    # On a tie, the driver announces a resume before a sample, then a heartbeat.
    priority = {"online": 0, "pause": 0, "resume": 0, "sample": 1, "heartbeat": 2}
    for number, e in enumerate(events, 1):
        if type(e) is not dict or type(e.get("event")) is not str or e["event"] not in priority:
            raise ValueError(f"message {number}: unknown message")
        kind = e["event"]
        fields = base | {"sampled_ms", "temp_c"} if kind == "sample" else base
        if e.keys() != fields or e["source"] != "synthetic" or e["boot"] != "0" * 16:
            raise ValueError(f"message {number}: unexpected fields or origin")
        if any(type(e[k]) is not int for k in fields & {"session", "seq", "uptime_ms", "sampled_ms"}):
            raise ValueError(f"message {number}: expected integer counters")
        key = (e["uptime_ms"], priority[kind])
        if key <= prev or e["session"] != 1:
            raise ValueError(f"message {number}: unexpected event order or session")
        prev = key
        if kind == "sample":
            if type(e["temp_c"]) not in (float, Decimal):
                raise ValueError(f"message {number}: expected numeric temperature")
            if len(samples) >= len(sample_sequences) or e["seq"] != sample_sequences[len(samples)]:
                raise ValueError(f"message {number}: unexpected sample sequence")
            samples.append(e)
            seq = e["seq"]
        elif e["seq"] != seq:
            raise ValueError(f"message {number}: message sequence differs from last conversion")
    # Independent schedule for the one-second driver, not just agreement
    # between two recordings of a potentially shifted trial.
    for kind, seconds in {"heartbeat": range(10, 171, 10), "pause": [91],
                          "resume": [170], "online": [0],
                          "sample": [1, 31, 61, 140, 170]}.items():
        if [e["uptime_ms"] for e in events if e["event"] == kind] != [s*1000 for s in seconds]:
            raise ValueError(f"unexpected {kind} cadence")
    actual = [(e["uptime_ms"], e["sampled_ms"], Decimal(str(e["temp_c"]))) for e in samples]
    # This driver emits every new conversion immediately. Only the fourth
    # sample is cached. A matching CSV cannot establish either property.
    for i in (0, 1, 2, 4):
        if actual[i][0] != actual[i][1]:
            raise ValueError(f"sample {i + 1}: conversion time differs from emission time")
    if actual[3][1:] != actual[2][1:] or actual[3][0] <= actual[3][1]:
        raise ValueError("sequence 3 must repeat the cached timestamp and temperature")
    demo = Path(__file__).resolve().parents[1] / "demo.csv"
    with demo.open(encoding="utf-8-sig", newline="") as f:
        expected = list(reference_samples(f))
    if actual != expected:
        raise ValueError("sample times or temperatures differ from demo.csv")


def reference_samples(stream):
    rows = csv.reader(stream, strict=True)
    monitor = Monitor()
    try:
        if next(rows, None) != HEADER:
            raise ValueError("unexpected columns")
        for received, event, sampled, temp in rows:
            at = int(received)
            stamp = int(sampled) if sampled else None
            value = Decimal(temp) if temp else None
            # Validate every row with the replay's format and ordering rules.
            # Rejected (but well-formed) samples remain part of the CSV.
            monitor.observe(at, event, stamp, float(value) if value is not None else None)
            if event == "sample" and at <= 170:
                yield at * 1000, stamp * 1000, value
    except (ValueError, ArithmeticError, csv.Error) as exc:
        raise ValueError(f"demo.csv line {rows.line_num or 1}: invalid reference data") from exc


def reject_constant(value):
    raise ValueError("invalid JSON number")


def read_trace(stream):
    for number in range(1, 26):
        line = stream.readline(258)
        if not line:
            raise ValueError(f"message {number}: missing")
        if len(line) > 257:
            raise ValueError(f"message {number}: oversized")
        try:
            record = json.loads(line, parse_float=Decimal, parse_constant=reject_constant,
                                object_pairs_hook=unique_fields)
        except (json.JSONDecodeError, UnicodeError, ArithmeticError) as exc:
            raise ValueError(f"message {number}: invalid JSON") from exc
        except ValueError as exc:
            raise ValueError(f"message {number}: {exc}") from exc
        yield record
    if stream.read(1):
        raise ValueError("unexpected data at message 26")


if __name__ == "__main__":
    try:
        check(list(read_trace(sys.stdin.buffer)))
    except (ValueError, ArithmeticError, OSError) as error:
        sys.exit(str(error))
    print("5 matching sample messages, 17 heartbeats, 1 cached reading")
