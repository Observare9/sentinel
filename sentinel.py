"""Replay a single controller's events against a reading-age limit."""

import argparse
import csv
from contextlib import contextmanager
import sys
from dataclasses import dataclass
from typing import TextIO


@dataclass(frozen=True)
class Transition:
    at: int
    state: str
    reason: str


@dataclass(frozen=True)
class Rejection:
    received: int
    sampled: int
    reason: str


class Monitor:
    """Integer seconds on one timeline. A timeout wins a tie with a new event."""

    def __init__(self, timeout: int = 90):
        if type(timeout) is not int or timeout <= 0:
            raise ValueError("timeout must be positive whole seconds")
        self.timeout = timeout
        self.now = 0
        self.state = "UNKNOWN"
        self.session_start = None
        self.last_sample = None
        self.deadline = None
        self.history: list[Transition] = []
        self.rejections: list[Rejection] = []

    def _rejection_reason(self, sampled: int) -> str | None:
        """Give one reason, checking session membership before sample age."""
        if self.session_start is None:
            return "no active session"
        if sampled < self.session_start:
            return "predates current session"
        if self.last_sample is not None and sampled <= self.last_sample:
            return "duplicate timestamp" if sampled == self.last_sample else "out of order"
        if sampled + self.timeout <= self.now:
            return "expired on arrival"
        return None

    def _change(self, at: int, state: str, reason: str):
        if self.state != state:
            self.history.append(Transition(at, state, reason))
            self.state = state

    def _advance(self, at: int):
        if at < self.now:
            raise ValueError("receipt time must be nonnegative and ordered")
        if self.deadline is not None and self.deadline <= at:
            self._change(self.deadline, "STALE", "no fresh sample")
            self.deadline = None
        self.now = at

    def observe(self, at: int, event: str, sampled_at=None, temp_c=None):
        """Validate before advancing. Return False for an ignored sample."""
        if type(at) is not int:
            raise ValueError("receipt time must be whole seconds")
        if type(event) is not str or event not in {"online", "offline", "sample", "tick"}:
            raise ValueError(f"unknown event {event!r}")
        if event == "sample":
            if type(sampled_at) is not int or not 0 <= sampled_at <= at:
                raise ValueError("sample timestamp missing or outside timeline")
            if (type(temp_c) not in (int, float) or
                    not -sys.float_info.max <= temp_c <= sys.float_info.max):
                raise ValueError("temperature must be finite")
        elif sampled_at is not None or temp_c is not None:
            raise ValueError("only sample rows carry a timestamp and temperature")

        self._advance(at)
        if event == "offline":
            self.session_start = self.deadline = None
            self._change(at, "OFFLINE", "broker reported disconnect")
        elif event == "online" and self.session_start is None:
            self.session_start = at
            self.deadline = at + self.timeout
            self._change(at, "WAITING", "awaiting first sample")
        elif event == "sample":
            reason = self._rejection_reason(sampled_at)
            if reason:
                self.rejections.append(Rejection(at, sampled_at, reason))
                return False
            self.last_sample = sampled_at
            self.deadline = sampled_at + self.timeout
            self._change(at, "FRESH", f"{temp_c:g} C")
        return True


HEADER = ["received_s", "event", "sampled_s", "temp_c"]


def csv_rows(source: TextIO):
    """Keep the physical line number even when a quoted field spans lines."""
    reader = csv.reader(source, strict=True)
    try:
        for row in reader:
            yield reader.line_num, row
    except csv.Error as exc:
        raise ValueError(f"line {reader.line_num}: {exc}") from exc


def replay_limits(source: TextIO, timeouts: list[int]) -> list[Monitor]:
    """Apply each policy to the same stream, without rewinding or buffering the CSV."""
    monitors = [Monitor(timeout) for timeout in timeouts]
    if not monitors:
        raise ValueError('expected at least one timeout')
    rows = csv_rows(source)
    if next(rows, (0, None))[1] != HEADER:
        raise ValueError("expected header " + ",".join(HEADER))
    line = None
    for line, row in rows:
        try:
            received, event, sampled, value = row
            at = int(received)
            stamp = int(sampled) if sampled else None
            temp = float(value) if value else None
            for monitor in monitors:
                monitor.observe(at, event, stamp, temp)
        except ValueError as exc:
            raise ValueError(f"line {line}: {exc}") from exc
    if line is None:
        raise ValueError("expected at least one event after the header")
    return monitors


def replay(source: TextIO, timeout: int = 90) -> tuple[Monitor, int]:
    monitor, = replay_limits(source, [timeout])
    return monitor, len(monitor.rejections)


@contextmanager
def open_trace(path: str):
    if path == "-":
        if not sys.stdin.isatty():
            sys.stdin.reconfigure(encoding="utf-8-sig", newline="")
        yield sys.stdin
    else:
        with open(path, encoding="utf-8-sig", newline="") as source:
            yield source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", help="CSV file, or - for stdin")
    parser.add_argument("--timeout", type=int, default=90, help="sample expiry in seconds")
    parser.add_argument("--fail-on-alert", action="store_true",
                        help="exit 1 if any STALE or OFFLINE transition occurred")
    parser.add_argument("--explain", action="store_true",
                        help="list ignored samples with receipt time, sample time and reason")
    args = parser.parse_args()
    try:
        with open_trace(args.trace) as source:
            monitor, ignored = replay(source, args.timeout)
    except (ValueError, csv.Error, OSError) as exc:
        parser.error(str(exc))

    for change in monitor.history:
        print(f"{change.at:>5}s  {change.state:<8} {change.reason}")
    if args.explain and monitor.rejections:
        print("Ignored samples (receipt time followed by reported time)")
        for item in monitor.rejections:
            print(f"{item.received:>5}s  {item.sampled:>5}s  {item.reason}")
    alerts = sum(c.state in {"STALE", "OFFLINE"} for c in monitor.history)
    print(f"Alerts: {alerts} | Ignored samples: {ignored} | Final: {monitor.state}")
    return int(args.fail_on_alert and alerts > 0)


if __name__ == "__main__":
    sys.exit(main())
