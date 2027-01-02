"""Checks for the synthetic trial that run without a C compiler."""

import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bench.verify import check, read_trace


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
    def test_reader_identifies_the_bad_message_in_a_batch(self):
        for bad, reason in [(b"", "missing"), (b"x" * 258, "oversized"),
                            (b'{"seq":3,"seq":4}\n', "duplicate"), (b"{\n", "invalid JSON"),
                            (b'{"temp_c":NaN}\n', "invalid JSON"),
                            (b'{"temp_c":Infinity}\n', "invalid JSON"),
                            (b'\xff\n', "invalid JSON")]:
            with self.subTest(reason=reason):
                stream = io.BytesIO(b"{}\n" * 18 + bad)
                with self.assertRaisesRegex(ValueError, f"message 19: {reason}"):
                    list(read_trace(stream))

    def test_reader_rejects_trailing_data(self):
        with self.assertRaisesRegex(ValueError, "message 26"):
            list(read_trace(io.BytesIO(b"{}\n" * 26)))

    def test_demo_export_with_utf8_signature(self):
        data = Path(__file__).with_name("demo.csv").read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as folder:
            demo = Path(folder) / "demo.csv"
            demo.write_text(data, encoding="utf-8-sig")
            with patch("bench.verify.__file__", str(demo.parent / "bench" / "verify.py")):
                check(trial())

    def test_bad_reference_csv_identifies_the_line(self):
        header = "received_s,event,sampled_s,temp_c\n"
        for bad in ("1,sample,1", "1,sample,1,22.1,extra", "1,sample,1,oops",
                    "1,sample,1,Infinity", '1,sample,1,"22.1'):
            with self.subTest(row=bad), patch("bench.verify.Path.open",
                                               return_value=io.StringIO(header + bad)):
                with self.assertRaisesRegex(ValueError, "demo.csv line 2"):
                    check(trial())

    def test_matching_samples_do_not_certify_malformed_reference_events(self):
        data = Path(__file__).with_name("demo.csv").read_text(encoding="utf-8")
        # The bench compares only samples through 170, but the source must
        # still be a valid Sentinel trace, including non-samples and its tail.
        for old, bad, line in [
            ("100,online,,", "100,unknown,,", 6),
            ("100,online,,", "100,online,61,22.4", 6),
            ("151,tick,,", "139,tick,,", 8),
            ("215,sample,215,22.2", "215,sample,216,22.2", 13),
        ]:
            with self.subTest(row=bad), patch("bench.verify.Path.open",
                                               return_value=io.StringIO(data.replace(old, bad))):
                with self.assertRaisesRegex(ValueError, f"demo.csv line {line}:"):
                    check(trial())

    def test_bad_sample_sequence_is_reported_before_the_next_heartbeat(self):
        # A bad sample must not reset the verifier's expected sequence.
        for index, event in enumerate(trial()):
            if event["event"] != "sample":
                continue
            with self.subTest(message=index + 1):
                events = trial()
                events[index]["seq"] += 1
                with self.assertRaisesRegex(ValueError, f"^message {index + 1}: unexpected sample sequence"):
                    check(events)

    def test_locate_invalid_records_without_printing_their_contents(self):
        for index, change, reason in [
            (0, {"event": "unrecognized"}, "unknown message"),
            (1, {"temp_c": "bad"}, "expected numeric temperature"),
            (8, {"source": "other"}, "unexpected fields or origin"),
            (14, {"seq": True}, "expected integer counters"),
            (19, {"seq": 8}, "message sequence differs from last conversion"),
            (24, {"session": 2}, "unexpected event order or session"),
        ]:
            with self.subTest(message=index + 1):
                events = trial()
                events[index].update(change)
                with self.assertRaisesRegex(ValueError, f"^message {index + 1}: {reason}$"):
                    check(events)

    def test_complete_trial(self):
        check(trial())

    def matching_csv(self, samples):
        csv = "received_s,event,sampled_s,temp_c\n" + "".join(
            f"{e['uptime_ms']//1000},sample,{e['sampled_ms']//1000},{e['temp_c']}\n"
            for e in samples)
        return patch("bench.verify.Path.open", return_value=io.StringIO(csv))

    def test_matching_csv_cannot_hide_a_broken_conversion_clock(self):
        # The synthetic driver emits fresh conversions on the tick that samples them.
        for index, stamp in [(0, -1), (1, 32), (4, 61)]:
            with self.subTest(index=index, stamp=stamp):
                events = trial()
                samples = [e for e in events if e["event"] == "sample"]
                samples[index]["sampled_ms"] = stamp * 1000
                with self.matching_csv(samples), self.assertRaisesRegex(ValueError, "conversion time"):
                    check(events)

    def test_matching_csv_cannot_hide_shifted_sample_cadence(self):
        # Keep the sample/heartbeat order, sequence and cached value correct.
        # A shared change in the driver and CSV must not move the scheduled ticks.
        for index, at in ((1, 32), (3, 141)):
            with self.subTest(index=index, at=at):
                events = trial()
                samples = [e for e in events if e["event"] == "sample"]
                samples[index]["uptime_ms"] = at * 1000
                if index != 3:
                    samples[index]["sampled_ms"] = at * 1000
                events.sort(key=lambda e: (e["uptime_ms"],
                                           {"sample": 1, "heartbeat": 2}.get(e["event"], 0)))
                with self.matching_csv(samples), self.assertRaisesRegex(ValueError, "sample cadence"):
                    check(events)

    def test_matching_csv_cannot_turn_a_new_reading_into_a_repeat(self):
        for stamp, temp in [(140, 22.4), (61, 24.0)]:
            with self.subTest(stamp=stamp, temp=temp):
                events = trial()
                samples = [e for e in events if e["event"] == "sample"]
                samples[3].update(sampled_ms=stamp * 1000, temp_c=temp)
                with self.matching_csv(samples), self.assertRaisesRegex(ValueError, "cached"):
                    check(events)
