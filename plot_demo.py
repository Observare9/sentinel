"""Regenerate timeline.svg from the public fixture with only the standard library."""

from pathlib import Path

from sentinel import replay_limits

ROOT = Path(__file__).resolve().parent
COLORS = {
    "WAITING": "#b4ada0", "FRESH": "#19705d", "STALE": "#d88c28", "OFFLINE": "#bb3e38"
}


def x(seconds):
    return 154 + seconds * 3.7


def check_annotations(monitor):
    """This figure has fixed labels and coordinates for the published demo."""
    expected = [(0, "WAITING"), (1, "FRESH")]
    if monitor.timeout in (60, 90):
        expected.extend([(61 + monitor.timeout, "STALE"), (170, "FRESH")])
    expected.extend([(190, "OFFLINE"), (210, "WAITING"), (215, "FRESH")])
    if (monitor.now != 240 or
            [(event.at, event.state) for event in monitor.history] != expected):
        raise ValueError("demo.csv does not match the fixed timeline annotations")


def render():
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1080" height="344" '
        'viewBox="0 0 1080 344" role="img" aria-labelledby="title desc">',
        '<title id="title">When does a silent sensor become stale?</title>',
        '<desc id="desc">Three simulated replays. The last reading was at 61 seconds. '
        'Fresh readings resume at 170 seconds. The 120 second timeout misses the gap. '
        'All three runs register a subsequent disconnect at 190 seconds.</desc>',
        '<rect width="1080" height="344" rx="12" fill="#faf7f0"/>',
        '<g font-family="Segoe UI, Helvetica, sans-serif" fill="#232927">',
        '<text x="32" y="38" font-weight="700" font-size="23">Sentinel / Sample freshness</text>',
        '<text x="1042" y="38" text-anchor="end" font-size="15">SYNTHETIC TRACE  /  240 s</text>',
        '<text x="32" y="75" font-size="16">Timeout</text>',
    ]
    for i, (label, color) in enumerate(COLORS.items()):
        left = 154 + i * 146
        svg.append(f'<rect x="{left}" y="62" width="14" height="14" fill="{color}"/>')
        svg.append(f'<text x="{left+22}" y="75" font-size="15">{label.title()}</text>')

    with (ROOT / "demo.csv").open(encoding="utf-8-sig", newline="") as fixture:
        monitors = replay_limits(fixture, [60, 90, 120])
    for i, monitor in enumerate(monitors):
        check_annotations(monitor)
        y = 119 + i * 56
        svg.append(f'<text x="32" y="{y+24}" font-size="19" font-weight="600">{monitor.timeout} s</text>')
        starts = [change.at for change in monitor.history]
        for event, end in zip(monitor.history, starts[1:] + [monitor.now]):
            svg.append(f'<rect x="{x(event.at):.1f}" y="{y}" width="{x(end)-x(event.at):.1f}" '
                       f'height="36" fill="{COLORS[event.state]}"/>')
            if event.state == "STALE":
                mid = (x(end) + x(event.at)) / 2
                svg.append(f'<text x="{mid:.1f}" y="{y+24}" text-anchor="middle" '
                           f'font-size="16" font-weight="700">{end-event.at} s</text>')

    for sec, label in ((61, "Last sample"), (170, "Resumes")):
        svg.append(f'<text x="{x(sec)}" y="107" text-anchor="middle" font-size="15">{label}</text>')
        svg.append(f'<path d="M{x(sec)} 111v164" stroke="#172725" stroke-dasharray="4 3"/>')
    for sec in (0, 61, 121, 151, 170, 190, 215, 240):
        svg.append(f'<text x="{x(sec)}" y="294" font-size="15" text-anchor="middle">{sec}s</text>')
    svg.append('<text x="32" y="325" font-size="16">Amber labels show time spent stale before recovery. '
               'The later disconnect lasts 20 seconds in every run.</text></g></svg>')
    return "\n".join(svg) + "\n"


if __name__ == "__main__":
    try:
        page = render()
        (ROOT / "timeline.svg").write_text(page, encoding="utf-8", newline="\n")
    except (OSError, ValueError) as exc:
        raise SystemExit(str(exc)) from None
