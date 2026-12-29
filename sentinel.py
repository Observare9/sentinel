"""Replay a single controller's events against a reading-age limit."""

import sys
from dataclasses import dataclass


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
