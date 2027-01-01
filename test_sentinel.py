"""Run with python -m unittest -v from the project directory."""

import io
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from compare import summarize
from plot_demo import render
from sentinel import Monitor, replay, replay_limits

ROOT = Path(__file__).resolve().parent


class FreshnessTests(unittest.TestCase):
    def setUp(self):
        self.node = Monitor(timeout=90)
        self.node.observe(0, "online")

    def test_online_alone_times_out(self):
        self.node.observe(89, "tick")
        self.assertEqual(self.node.state, "WAITING")
        self.node.observe(90, "tick")
        self.assertEqual(self.node.state, "STALE")

    def test_duplicate_online_does_not_extend_deadline(self):
        self.node.observe(1, "sample", 1, 20)
        self.node.observe(85, "online")
        self.node.observe(92, "tick")
        self.assertEqual(self.node.history[-1].at, 91)

    def test_equal_values_with_new_timestamps_are_fresh(self):
        for t in (1, 61, 121, 181):
            self.assertTrue(self.node.observe(t, "sample", t, 18))
        self.assertEqual(self.node.deadline, 271)
        self.assertEqual(len(self.node.history), 2)

    def test_delayed_delivery_expires_from_measurement(self):
        self.node.observe(65, "sample", 10, 23)
        self.node.observe(120, "tick")
        self.assertEqual(self.node.history[-1].at, 100)

    def test_timeout_precedes_sample_at_boundary(self):
        self.node.observe(1, "sample", 1, 20)
        self.node.observe(91, "sample", 91, 21)
        self.assertEqual([(c.at, c.state) for c in self.node.history[-2:]],
                         [(91, "STALE"), (91, "FRESH")])

    def test_old_or_duplicate_sample_does_not_extend_deadline(self):
        self.node.observe(30, "sample", 30, 4)
        for t in (15, 30):
            self.assertFalse(self.node.observe(80, "sample", t, 7))
        self.assertEqual(self.node.deadline, 120)

    def test_expired_first_sample_cannot_clear_stale(self):
        self.assertFalse(self.node.observe(120, "sample", 30, 4))
        self.assertEqual(self.node.state, "STALE")

    def test_disconnect_cancels_pending_timeout(self):
        self.node.observe(1, "sample", 1, 20)
        self.node.observe(3, "offline")
        self.assertFalse(self.node.observe(5, "sample", 4, 23))
        self.node.observe(130, "tick")
        self.assertEqual(self.node.state, "OFFLINE")

    def test_reconnect_requires_new_observation(self):
        self.node.observe(2, "offline")
        self.node.observe(12, "online")
        self.assertFalse(self.node.observe(13, "sample", 10, 20))
        self.assertEqual(self.node.state, "WAITING")
        self.node.observe(15, "sample", 14, 19)
        self.assertEqual(self.node.state, "FRESH")

    def test_one_alert_per_silent_period(self):
        for t in (91, 100, 180):
            self.node.observe(t, "tick")
        self.assertEqual(len(self.node.history), 2)
        self.node.observe(181, "sample", 181, 4)
        self.node.observe(300, "tick")
        self.assertEqual([c.at for c in self.node.history if c.state == "STALE"],
                         [90, 271])

    def test_rejections_preserve_original_sample_times_and_reasons(self):
        self.node.observe(10, "sample", 10, 22)
        self.node.observe(15, "sample", 8, 21)
        self.node.observe(16, "sample", 10, 22)
        self.node.observe(110, "sample", 20, 23)
        self.node.observe(111, "offline")
        self.node.observe(112, "sample", 112, 24)
        self.node.observe(120, "online")
        self.node.observe(121, "sample", 10, 22)
        self.assertEqual([(r.received, r.sampled, r.reason) for r in self.node.rejections], [
            (15, 8, "out of order"),
            (16, 10, "duplicate timestamp"),
            (110, 20, "expired on arrival"),
            (112, 112, "no active session"),
            (121, 10, "predates current session"),
        ])
        self.assertEqual(self.node.state, "WAITING")
        self.assertEqual(self.node.deadline, 210)

    def test_bad_sample_is_rejected_before_state_change(self):
        for stamp, temp in [(20, float("inf")), (1, float("nan")), (101, 19), (-1, 0)]:
            with self.subTest(stamp=stamp), self.assertRaises(ValueError):
                self.node.observe(100, "sample", stamp, temp)
        self.assertEqual(self.node.now, 0)
        self.assertEqual(self.node.state, "WAITING")

    def test_rejects_backward_time(self):
        self.node.observe(4, "tick")
        with self.assertRaises(ValueError):
            self.node.observe(3, "offline")

    def test_bad_timeout(self):
        with self.assertRaises(ValueError):
            Monitor(0)


class TraceTests(unittest.TestCase):
    def test_explain_shows_why_both_demo_recoveries_were_delayed(self):
        run = subprocess.run([sys.executable, "sentinel.py", "demo.csv", "--explain"],
                             cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertRegex(run.stdout, r"140s\s+61s\s+duplicate timestamp")
        self.assertRegex(run.stdout, r"211s\s+170s\s+predates current session")
        self.assertIn("Alerts: 2 | Ignored samples: 2 | Final: FRESH", run.stdout)

    def test_piped_utf8_export_matches_file_replay(self):
        plain = subprocess.run([sys.executable, "sentinel.py", "demo.csv"], cwd=ROOT,
                               capture_output=True, check=True)
        data = (ROOT / "demo.csv").read_text(encoding="utf-8").encode("utf-8-sig")
        pipe = subprocess.run([sys.executable, "sentinel.py", "-"], cwd=ROOT,
                              input=data, capture_output=True)
        self.assertEqual(pipe.returncode, 0, pipe.stderr)
        self.assertEqual(pipe.stdout, plain.stdout)

    def test_clean_stdin_succeeds_with_alert_gate_enabled(self):
        run = subprocess.run([sys.executable, "sentinel.py", "-", "--fail-on-alert", "--explain"],
                             input="received_s,event,sampled_s,temp_c\n0,online,,\n1,sample,1,20\n",
                             cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout.splitlines()[-1], "Alerts: 0 | Ignored samples: 0 | Final: FRESH")

    def test_alert_exit_code_includes_a_same_second_recovery(self):
        for at, status, summary in [(90, 0, (None, 0, 0, 0)), (91, 1, (91, 1, 0, 0)),
                                    (92, 1, (91, 1, 1, 0))]:
            with self.subTest(arrival=at):
                data = ("received_s,event,sampled_s,temp_c\n0,online,,\n1,sample,1,20\n"
                        f"{at},sample,{at},20\n")
                run = subprocess.run([sys.executable, "sentinel.py", "-", "--fail-on-alert"],
                                     cwd=ROOT, input=data, capture_output=True, text=True)
                self.assertEqual(run.returncode, status, run.stderr)
                self.assertTrue(run.stdout.rstrip().endswith("Final: FRESH"))
                self.assertEqual(summarize(replay(io.StringIO(data))[0]), summary)

    def test_disconnect_alone_trips_the_gate_after_recovery(self):
        # No stale interval. Repeated disconnects count once, and the first
        # session's deadline (91) cannot interrupt the recovered reading.
        data = ("received_s,event,sampled_s,temp_c\n0,online,,\n1,sample,1,20\n"
                "10,offline,,\n11,offline,,\n12,online,,\n12,sample,1,20\n"
                "13,sample,13,20\n91,tick,,\n")
        node, ignored = replay(io.StringIO(data))
        self.assertEqual(summarize(node), (None, 0, 0, 1))
        self.assertEqual(ignored, 1)
        self.assertEqual(node.deadline, 103)
        run = subprocess.run([sys.executable, "sentinel.py", "-", "--fail-on-alert"],
                             cwd=ROOT, input=data, capture_output=True, text=True)
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertEqual(run.stdout.splitlines()[-1], "Alerts: 1 | Ignored samples: 1 | Final: FRESH")

    def test_published_comparison(self):
        for seconds, expected in [(60, (121, 1, 49, 1)), (90, (151, 1, 19, 1)),
                                  (120, (None, 0, 0, 1))]:
            with self.subTest(timeout=seconds), (ROOT / "demo.csv").open() as trace:
                node, ignored = replay(trace, seconds)
                self.assertEqual(summarize(node), expected)
                self.assertEqual(ignored, 2)

    def test_limits_disagree_on_a_late_sample_then_recover_together(self):
        # At receipt the reading is exactly 60 seconds old. The shorter policy
        # rejects both deliveries. The longer one rejects only the duplicate.
        data = ("received_s,event,sampled_s,temp_c\n0,online,,\n65,sample,5,22\n"
                "70,sample,5,22\n80,sample,80,23\n95,tick,,\n")
        expected = {"60": ["60", "60", "1", "20", "0", "2"],
                    "90": ["90", "-", "0", "0", "0", "1"]}
        for limits in (("60", "90"), ("90", "60")):
            with self.subTest(limits=limits):
                run = subprocess.run([sys.executable, "compare.py", "-", *limits],
                                     input=data, cwd=ROOT, capture_output=True, text=True)
                self.assertEqual(run.returncode, 0, run.stderr)
                rows = [line.split() for line in run.stdout.splitlines()[1:]]
                self.assertEqual(rows, [expected[limit] for limit in limits])

    def test_multiple_gaps_with_incomplete_recovery(self):
        node = Monitor(timeout=10)
        node.observe(0, "online")
        node.observe(13, "sample", 13, 19)
        node.observe(30, "tick")
        self.assertEqual(summarize(node), (10, 2, 10, 0))

    def test_disconnect_around_expiry_then_immediate_reconnect(self):
        # Sample 5 expires at 95. Only the time before disconnect counts
        # toward the gap, even if a cached reading arrives on reconnect.
        for at, expected in [(94, (None, 0, 0, 1)), (95, (95, 1, 0, 1)), (96, (95, 1, 1, 1))]:
            with self.subTest(disconnect=at):
                data = ("received_s,event,sampled_s,temp_c\n0,online,,\n15,sample,5,22\n"
                        f"{at},offline,,\n{at},online,,\n{at},sample,5,22\n"
                        "101,sample,100,22\n189,tick,,\n")
                node, ignored = replay(io.StringIO(data))
                self.assertEqual(summarize(node), expected)
                self.assertEqual(ignored, 1)
                self.assertEqual(node.rejections[0].reason, "predates current session")
                self.assertEqual((node.state, node.deadline), ("FRESH", 190))

    def test_disconnect_stops_accumulating_stale_time(self):
        node = Monitor(timeout=10)
        node.observe(0, "online")
        node.observe(12, "offline")
        node.observe(30, "tick")
        self.assertEqual(summarize(node), (10, 1, 2, 1))

    def test_chart_matches_fixture(self):
        self.assertEqual(render(), (ROOT / "timeline.svg").read_text(encoding="utf-8"))

    def test_chart_reads_one_snapshot_for_all_three_limits(self):
        expected = (ROOT / "timeline.svg").read_text(encoding="utf-8")
        data = (ROOT / "demo.csv").read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as folder:
            fixture = Path(folder) / "demo.csv"
            for encoding in ("utf-8", "utf-8-sig"):
                fixture.write_text(data, encoding=encoding)
                with self.subTest(encoding=encoding), patch("plot_demo.ROOT", fixture.parent), \
                        patch.object(Path, "open", autospec=True, side_effect=Path.open) as read:
                    self.assertEqual(render(), expected)
                    read.assert_called_once()

    def test_timeline_refuses_trace_that_contradicts_the_fixed_annotations(self):
        source = (ROOT / "demo.csv").read_text(encoding="utf-8")
        for original, changed in (
            ("240,tick", "300,tick"),
            ("170,sample,170", "175,sample,175"),
            ("190,offline", "195,offline"),
            ("61,sample,61", "62,sample,62"),
        ):
            with self.subTest(changed=changed), tempfile.TemporaryDirectory() as folder:
                fixture = Path(folder) / "demo.csv"
                fixture.write_text(source.replace(original, changed), encoding="utf-8")
                with patch("plot_demo.ROOT", fixture.parent):
                    with self.assertRaisesRegex(ValueError, "timeline annotations"):
                        render()

    def test_piped_comparison_matches_independent_replays(self):
        limits = [120, 60, 90, 60]
        data = (ROOT / "demo.csv").read_bytes()
        run = subprocess.run([sys.executable, "compare.py", "-", *map(str, limits)],
                             cwd=ROOT, input=data, capture_output=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        expected = []
        for limit in limits:
            node, ignored = replay(io.StringIO(data.decode()), limit)
            first, gaps, seconds, disconnects = summarize(node)
            expected.append([str(limit), "-" if first is None else str(first),
                             str(gaps), str(seconds), str(disconnects), str(ignored)])
        self.assertEqual([line.split() for line in run.stdout.decode().splitlines()[1:]],
                         expected)

    def test_late_parse_error_aborts_every_comparison(self):
        run = subprocess.run([sys.executable, "compare.py", "-", "60", "90"], cwd=ROOT,
                             input=(ROOT / "demo.csv").read_bytes() + b'300,sample,300,"oops',
                             capture_output=True)
        self.assertEqual(run.returncode, 2)
        self.assertEqual(run.stdout, b"")
        self.assertIn(b"line ", run.stderr)

    def test_invalid_limits_do_not_consume_a_stream(self):
        for limits in ([], [0], [60, -1], [True]):
            with self.subTest(limits=limits):
                source = io.StringIO("received_s,event,sampled_s,temp_c\n0,online,,\n")
                with self.assertRaises(ValueError):
                    replay_limits(source, limits)
                self.assertEqual(source.tell(), 0)

    def test_bad_comparison_does_not_print_partial_results(self):
        run = subprocess.run([sys.executable, "compare.py", "demo.csv", "60", "0"],
                             cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(run.returncode, 2)
        self.assertEqual(run.stdout, "")
        self.assertIn("timeout must be positive", run.stderr)

    def test_example(self):
        with (ROOT / "demo.csv").open() as trace:
            node, ignored = replay(trace)
        self.assertEqual(ignored, 2)
        self.assertEqual([(c.at, c.state) for c in node.history], [
            (0, "WAITING"), (1, "FRESH"), (151, "STALE"), (170, "FRESH"),
            (190, "OFFLINE"), (210, "WAITING"), (215, "FRESH"),
        ])

    def test_unclosed_quote_identifies_the_line_without_partial_output(self):
        data = 'received_s,event,sampled_s,temp_c\n0,online,,\n5,sample,5,"19\n'
        run = subprocess.run([sys.executable, "sentinel.py", "-"], cwd=ROOT,
                             input=data, text=True, capture_output=True)
        self.assertEqual(run.returncode, 2)
        self.assertEqual(run.stdout, "")
        self.assertIn("line 3:", run.stderr)

    def test_row_errors_have_line_numbers(self):
        for bad in ("0,online,1,2", "1,invalid,,", "1,sample,,", "1,tick"):
            with self.subTest(row=bad), self.assertRaisesRegex(ValueError, "line 2"):
                replay(io.StringIO("received_s,event,sampled_s,temp_c\n" + bad))

    def test_cli_distinguishes_recovered_incident_from_clean_run(self):
        for extra, result in [([], 0), (["--fail-on-alert"], 1)]:
            run = subprocess.run([sys.executable, "sentinel.py", "demo.csv", *extra],
                                 cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(run.returncode, result, run.stderr)
            self.assertIn("Final: FRESH", run.stdout)


if __name__ == "__main__":
    unittest.main()
