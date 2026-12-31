"""Checks for the synthetic trial that run without a C compiler."""

import io
import unittest
from unittest.mock import patch

from bench.verify import check


def trial():
    messages = []

    def emit(at, kind, seq, **fields):
        messages.append(dict(boot="0" * 16, session=1, source="synthetic",
                             uptime_ms=at * 1000, event=kind, seq=seq, **fields))

    emit(0, "online", 0)
    emit(91, "pause", 3)
    emit(170, "resume", 3)
    for at in range(10, 171, 10):
        emit(at, "heartbeat", sum(at >= t for t in (1, 31, 61, 170)))
    for at, stamp, seq, temp in [(1, 1, 1, 22.1), (31, 31, 2, 22.3), (61, 61, 3, 22.4),
                                  (140, 61, 3, 22.4), (170, 170, 4, 22.6)]:
        emit(at, "sample", seq, sampled_ms=stamp * 1000, temp_c=temp)
    order = {"sample": 1, "heartbeat": 2}
    return sorted(messages, key=lambda e: (e["uptime_ms"], order.get(e["event"], 0)))


class BenchTests(unittest.TestCase):
    def test_complete_trial(self):
        check(trial())

    def test_matching_csv_cannot_turn_a_new_reading_into_a_repeat(self):
        for stamp, temp in [(140, 22.4), (61, 24.0)]:
            with self.subTest(stamp=stamp, temp=temp):
                events = trial()
                samples = [e for e in events if e["event"] == "sample"]
                samples[3].update(sampled_ms=stamp * 1000, temp_c=temp)
                csv = "received_s,event,sampled_s,temp_c\n" + "".join(
                    f"{e['uptime_ms']//1000},sample,{e['sampled_ms']//1000},{e['temp_c']}\n"
                    for e in samples)
                with patch("bench.verify.Path.open", return_value=io.StringIO(csv)):
                    with self.assertRaisesRegex(ValueError, "cached"):
                        check(events)
