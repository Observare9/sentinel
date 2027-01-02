import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from check import CAPTURE, evaluate, freeze, load_polls
from sentinel import Monitor
from viewer import build


class CaptureTests(unittest.TestCase):
    def setUp(self):
        self.data = load_polls()

    def test_utf8_signature_does_not_change_the_capture(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "export.csv"
            path.write_text(CAPTURE.read_text(encoding="utf-8"), encoding="utf-8-sig")
            self.assertEqual(load_polls(path), self.data)

    def test_viewer_matches_each_expiry_button(self):
        line, = (s for s in build.build().splitlines() if s.startswith("const runs = "))
        runs = json.loads(line.removeprefix("const runs = ").removesuffix(";"))
        self.assertEqual(set(runs), {"60", "90", "120"})
        for limit, (actual, held) in runs.items():
            self.assertEqual(actual, evaluate(self.data, int(limit)))
            self.assertEqual(held, evaluate(freeze(self.data), int(limit)))

    def test_viewer_requires_one_data_placeholder(self):
        original = (build.HERE / "view.html").read_text(encoding="utf-8")
        marker = "/*DATA*/null"
        with tempfile.TemporaryDirectory() as d, patch.object(build, "HERE", Path(d)):
            for malformed in (original.replace(marker, "null"),
                              original.replace(marker, marker + ";" + marker),
                              original.replace(marker, "null") + "\n<!--" + marker + "-->"):
                with self.subTest(count=malformed.count(marker)):
                    (Path(d) / "view.html").write_text(malformed, encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, "data placeholder"):
                        build.build()

    def test_viewer_refuses_data_that_contradicts_the_caption(self):
        shifted = self.data.copy()
        shifted[1] = shifted[1]._replace(poll_s=38)
        for trace in (self.data[:-1], shifted, freeze(self.data)):
            with self.subTest(trace=trace), patch.object(build, "load_polls", return_value=trace):
                with self.assertRaisesRegex(ValueError, "five-poll"):
                    build.build()

    def test_measured_window(self):
        self.assertEqual([row.poll_s for row in self.data], [7, 37, 67, 97, 127])
        self.assertEqual([row.reading_s for row in self.data], [0, 0, 60, 60, 120])
        actual = evaluate(self.data)
        self.assertEqual([p["age"] for p in actual], [7, 37, 7, 37, 7])
        self.assertEqual([p["state"] for p in actual], ["FRESH"] * 5)

    def test_frozen_window(self):
        held = freeze(self.data)
        for a, b in zip(self.data, held):
            self.assertEqual((a.poll_s, a.collector, a.usb), (b.poll_s, b.collector, b.usb))
            self.assertEqual(b[1:4], self.data[0][1:4])
        self.assertEqual([p["state"] for p in evaluate(held)], ["FRESH"] * 3 + ["STALE"] * 2)

    def test_values_do_not_set_the_deadline(self):
        flat = [p._replace(temperature_f=70.0, humidity_pct=32.0) for p in self.data]
        changing = [p._replace(reading_s=0) for p in self.data]
        self.assertEqual(evaluate(flat)[-1]["state"], "FRESH")
        self.assertEqual(evaluate(changing)[-1]["state"], "STALE")

    def test_expiry_sweep(self):
        # An independent oracle for this ordered fixture, including exact ties.
        for timeout in range(1, 131):
            for trace in (self.data, freeze(self.data)):
                for p in evaluate(trace, timeout):
                    expected = "STALE" if p["age"] >= timeout else "FRESH"
                    self.assertEqual(p["state"], expected, (p, timeout))

    def test_late_but_accepted(self):
        monitor = Monitor(60)
        monitor.observe(0, "online")
        self.assertTrue(monitor.observe(15, "sample", 5, 22))
        monitor.observe(70, "tick")
        self.assertEqual((monitor.state, monitor.history[-1].at), ("STALE", 65))
        self.assertLess(monitor.now, 15 + 60)

    def test_exact_expiry_between_polls(self):
        # Synthetic probes bracket the deadline that the five real polls skip.
        first = self.data[0]
        probes = [first._replace(poll_s=t) for t in (7, 89, 90, 91)]
        self.assertEqual([p["state"] for p in evaluate(probes)],
                         ["FRESH", "FRESH", "STALE", "STALE"])

    def test_bad_poll_reports_the_source_line(self):
        header, first, *_ = CAPTURE.read_text().splitlines()
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "input.csv"
            for bad in ["37,0", "37,0,bad,25,1,1", '37,0,"20,25,1,1']:
                with self.subTest(row=bad):
                    path.write_text(f"{header}\n{first}\n{bad}\n")
                    with self.assertRaisesRegex(ValueError, "line 3:"):
                        load_polls(path)

    def test_bad_inputs(self):
        header, row, *_ = CAPTURE.read_text().splitlines()
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "input.csv"
            for case in ["", header, "bad", row + "\n" + row, "7,8,70,25,1,1",
                         "7,0,nan,25,1,1", "7,0,70,101,1,1", "7,0,70,25,1,0"]:
                path.write_text(header + "\n" + case)
                with self.subTest(case=case), self.assertRaises(ValueError):
                    load_polls(path)
