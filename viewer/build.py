"""Build a single offline page. JavaScript only selects precomputed results."""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from check import evaluate, freeze, load_polls


def build():
    trace = load_polls()
    # The chart has five slots and the caption describes this specific recording.
    if ([p.poll_s for p in trace] != list(range(7, 128, 30))
            or len({p.reading_s for p in trace}) != 3):
        raise ValueError("capture does not match the five-poll viewer")
    runs = {limit: [evaluate(trace, limit), evaluate(freeze(trace), limit)]
            for limit in (60, 90, 120)}
    template = (HERE / "view.html").read_text(encoding="utf-8")
    marker = "/*DATA*/null"
    if template.count(marker) != 1 or template.splitlines().count(f"const runs = {marker};") != 1:
        raise ValueError("viewer template must contain exactly one data placeholder in the runs declaration")
    return template.replace(marker, json.dumps(runs, separators=(",", ":"), allow_nan=False))


if __name__ == "__main__":
    try:
        Path("Sentinel.html").write_text(build(), encoding="utf-8", newline="\n")
    except (OSError, ValueError) as exc:
        raise SystemExit(str(exc)) from None
