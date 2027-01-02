import ast
import io
import runpy
import shutil
import subprocess
import sys
import tempfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
import xml.etree.ElementTree as ET

from check import evaluate, freeze, load_polls
from windows import FILES, stats, chart, deadlines, phases, FOLDER


class Windows(TestCase):
    def test_capture_ends_before_or_at_frozen_deadline(self):
        first = load_polls(FILES[0])[0]
        for end, expected in [(89, (None, None, None)), (90, (90, 0, 83))]:
            with self.subTest(end=end), patch("windows.load_polls", return_value=[
                    first, first._replace(poll_s=end, reading_s=60)]):
                summary = stats(FILES[0])
                self.assertEqual((summary["first_frozen"], summary["lag"],
                                  summary["after_first_poll"]), expected)
                self.assertEqual(summary["oldest"], end - 60)

    def test_no_lookahead(self):
        for path in FILES:
            for trace in (load_polls(path), freeze(load_polls(path))):
                for limit in (60,90,120):
                    points = evaluate(trace, limit)
                    for k in range(1, len(trace)+1):
                        self.assertEqual(evaluate(trace[:k],limit),points[:k])
                        self.assertEqual(points[k-1]["state"] == "STALE",
                                         trace[k-1].poll_s-trace[k-1].reading_s >= limit)

    def test_same_second_is_not_an_update(self):
        first = load_polls(FILES[0])[0]
        trace = [first, first._replace(poll_s=60), first._replace(poll_s=90,reading_s=60)]
        self.assertEqual([p["state"] for p in evaluate(trace,60)],["FRESH","STALE","FRESH"])

    def test_reported_age_counts_are_distinct_from_timer_state(self):
        first = load_polls(FILES[0])[0]
        # An exporter can return an older timestamp after a newer one. The
        # replay rejects it but the capture table must still count its age.
        trace = [first, first._replace(poll_s=67, reading_s=60),
                 first._replace(poll_s=95, reading_s=0)]
        with patch("windows.load_polls", return_value=trace):
            summary = stats(FILES[0])
            self.assertEqual((summary["oldest"], summary["at60"], summary["at90"]), (95, 1, 1))
            self.assertEqual(deadlines(FILES[0], 60)["stale_polls"], 0)
            self.assertEqual(deadlines(FILES[0], 90)["stale_polls"], 0)

    def test_poll_results_and_timer_events_are_distinct(self):
        for f,limit,states,events,ties,duration,unresolved in [
            (FILES[0],60,0,2,0,14,False), (FILES[0],90,0,0,0,0,False),
            (FILES[1],60,12,16,0,446,True), (FILES[1],90,0,11,11,0,False)]:
            self.assertEqual(deadlines(f,limit),
                dict(limit=limit,stale_polls=states,deadlines=events,
                     same_second_clear=ties,open_at_end=unresolved,modeled_stale_s=duration))

    def test_chart_describes_both_runs_from_the_points_it_draws(self):
        data = [load_polls(path) for path in FILES]
        data[0][1] = data[0][1]._replace(poll_s=39)
        with patch("windows.load_polls", side_effect=data):
            desc = ET.fromstring(chart()).find("{*}desc").text
        self.assertIn("5 polls over 2 minutes", desc)
        self.assertIn("39 seconds", desc)
        self.assertIn("31 polls over 15 minutes", desc)
        self.assertIn("60 seconds", desc)

    def test_chart_with_a_single_observation(self):
        first = load_polls(FILES[0])[0]
        with patch("windows.load_polls", return_value=[first]):
            root = ET.fromstring(chart())
        self.assertEqual(len(root.findall(".//{*}circle")), 2)
        self.assertIn("1 poll at 0 seconds", root.find("{*}desc").text)

    def test_frozen_recording_stays_inside_the_shared_age_axis(self):
        first = load_polls(FILES[0])[0]
        short = [first, first._replace(poll_s=60)]
        long = freeze(load_polls(FILES[1]))
        with patch("windows.load_polls", side_effect=[short, long]):
            root = ET.fromstring(chart())
        dots = root.findall(".//{*}circle")
        self.assertEqual(len(dots), len(short) + len(long))
        ys = [float(dot.get("cy")) for dot in dots]
        self.assertTrue(all(140 <= y <= 320 for y in ys))
        self.assertAlmostEqual((320 - ys[1]) / (320 - ys[-1]), 60 / long[-1].poll_s, places=4)
        self.assertIn(f"{long[-1].poll_s} seconds old", root.find("{*}desc").text)

    def test_one_snapshot_per_capture_for_table_timers_and_plot(self):
        output = io.StringIO()
        with patch("check.load_polls", wraps=load_polls) as read, \
                patch.object(Path, "write_text") as write, redirect_stdout(output):
            runpy.run_module("windows", run_name="__main__")
        self.assertCountEqual([call.args[0] for call in read.call_args_list],
                              [*FILES, FOLDER / "fast.csv"])
        self.assertIn("long.csv", output.getvalue())
        write.assert_called_once_with(chart(), encoding="utf8", newline="\n")

    def test_chart_write_failure_does_not_print_comparison_table(self):
        output = io.StringIO()
        with patch.object(Path, "write_text", side_effect=PermissionError("chart unavailable")), \
                redirect_stdout(output):
            with self.assertRaisesRegex(SystemExit, "chart unavailable"):
                runpy.run_module("windows", run_name="__main__")
        self.assertEqual(output.getvalue(), "")

    def test_full_fast_capture_summary_includes_the_unused_phase_endpoint(self):
        fast = load_polls(FOLDER / "fast.csv")
        # The last point is deliberately outside the six equal-sized slices.
        # It must still contribute to the full recording's count and peak.
        fast[-1] = fast[-1]._replace(reading_s=0)
        output = io.StringIO()
        with patch("check.load_polls", side_effect=[*(load_polls(p) for p in FILES), fast]), \
                patch.object(Path, "write_text"), redirect_stdout(output):
            runpy.run_module("windows", run_name="__main__")
        lines = output.getvalue().splitlines()
        full, = (line for line in lines if line.startswith("fast.csv "))
        summary = ast.literal_eval(full.removeprefix("fast.csv "))
        ages = [p.poll_s - p.reading_s for p in fast]
        self.assertEqual((summary["rows"], summary["span"], summary["oldest"], summary["at60"]),
                         (97, 480, max(ages), sum(age >= 60 for age in ages)))
        self.assertEqual([tuple(map(int, line.split())) for line in lines[-6:]], phases())

    def test_bad_capture_names_the_file_before_writing_output(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for name in ("windows.py", "check.py", "compare.py", "sentinel.py"):
                shutil.copyfile(FOLDER.parent / name, root / name)
            evidence = root / "evidence"
            evidence.mkdir()
            for path in FILES:
                shutil.copyfile(path, evidence / path.name)
            (root / "viewer").mkdir()
            shutil.copyfile(FOLDER.parent / "viewer" / "build.py", root / "viewer" / "build.py")
            for tool, name, line, output in [
                ("windows.py", "long.csv", 33, evidence / "windows.svg"),
                ("check.py", "pi.csv", 7, None),
                ("viewer/build.py", "pi.csv", 7, root / "Sentinel.html"),
            ]:
                with self.subTest(tool=tool):
                    if output:
                        output.write_bytes(b"previous output")
                    data = (FOLDER / name).read_text(encoding="utf-8").rstrip()
                    (evidence / name).write_text(data + "\n1000,broken\n", encoding="utf-8")
                    result = subprocess.run([sys.executable, "-B", tool], cwd=root,
                                            capture_output=True, text=True)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertEqual(result.stdout, "")
                    self.assertIn(f"{name}: line {line}:", result.stderr)
                    self.assertNotIn("Traceback", result.stderr)
                    if output:
                        self.assertEqual(output.read_bytes(), b"previous output")

    def test_missing_fast_capture_fails_before_reporting_or_replacing_chart(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for name in ("windows.py", "check.py", "compare.py", "sentinel.py"):
                shutil.copyfile(FOLDER.parent / name, root / name)
            evidence = root / "evidence"
            evidence.mkdir()
            for path in FILES:
                shutil.copyfile(path, evidence / path.name)
            chart_path = evidence / "windows.svg"
            chart_path.write_bytes(b"previous chart")
            result = subprocess.run([sys.executable, "-B", "windows.py"], cwd=root,
                                    capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")
            self.assertIn("fast.csv", result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            self.assertEqual(chart_path.read_bytes(), b"previous chart")

    def test_plot_and_counts(self):
        body = chart()
        self.assertEqual(body,Path(FILES[0]).with_name("windows.svg").read_text(encoding="utf8"))
        self.assertEqual(len(ET.fromstring(body).findall(".//{*}circle")),36)
        self.assertEqual([stats(p)["first_frozen"] for p in FILES],[97,119])
        self.assertEqual([stats(p)["after_first_poll"] for p in FILES],[90,60])

    def test_phase_comparison_rejects_a_shifted_poll(self):
        data = load_polls(FOLDER / "fast.csv")
        # Count and total span are unchanged, but two adjacent intervals are wrong.
        data[44] = data[44]._replace(poll_s=data[44].poll_s + 1)
        with patch("windows.load_polls", return_value=data):
            with self.assertRaisesRegex(ValueError, "poll 45"):
                phases()

    def test_equal_start_offsets(self):
        data=load_polls(FOLDER/"fast.csv")
        self.assertEqual(len(data),97)
        self.assertEqual(data[-1].poll_s-data[0].poll_s,480)
        # Re-group as 16 blocks instead of taking every sixth element.
        blocks=[data[start:start+6] for start in range(0,96,6)]
        got=phases()
        self.assertEqual(len(got),6)
        for i, aligned in enumerate(zip(*blocks)):
            ages=[p.poll_s-p.reading_s for p in aligned]
            self.assertEqual(len(ages),16)
            self.assertEqual(got[i],(5*i,min(ages),max(ages),
                             sum(a>=60 for a in ages),sum(a>=90 for a in ages)))
