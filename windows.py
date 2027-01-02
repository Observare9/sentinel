"""Compare captured poll windows and start offsets. No interpolation or live queries."""
from pathlib import Path

from check import CAPTURE, evaluate, freeze, load_polls, run
from compare import summarize

FOLDER = CAPTURE.parent
FILES = [CAPTURE, FOLDER / "long.csv"]


def deadlines(path, limit):
    return _deadlines(load_polls(path), limit)


def _deadlines(polls, limit):
    node, points = run(polls, limit)
    _, transitions, seconds, _ = summarize(node)
    ties = sum(a.state == "STALE" and a.at == b.at for a,b in zip(node.history,node.history[1:]))
    return dict(limit=limit, stale_polls=sum(p["state"] == "STALE" for p in points),
                deadlines=transitions, same_second_clear=ties,
                open_at_end=(node.state == "STALE"), modeled_stale_s=seconds)


def stats(path):
    return _stats(load_polls(path))


def _stats(polls):
    # Count ages actually reported by the exporter, even if the timer
    # would reject an out-of-order sample and retain a newer timestamp.
    ages = [p.poll_s - p.reading_s for p in polls]
    held = evaluate(freeze(polls))
    hit = next((p["at"] for p in held if p["state"] == "STALE"), None)
    return dict(rows=len(polls), span=polls[-1].poll_s-polls[0].poll_s,
                stamps=len({p.reading_s for p in polls}),
                oldest=max(ages),
                at60=sum(age >= 60 for age in ages),
                at90=sum(age >= 90 for age in ages),
                first_frozen=hit, lag=None if hit is None else hit - 90,
                after_first_poll=None if hit is None else hit - polls[0].poll_s)


def phases():
    """Start every sixth poll at a different offset. Leave the endpoint out."""
    return _phases(load_polls(FOLDER / "fast.csv"))


def _phases(polls):
    if len(polls) != 97:
        raise ValueError("fast.csv: expected the full 97-poll trace")
    for i, poll in enumerate(polls):
        if poll.poll_s != polls[0].poll_s + 5 * i:
            raise ValueError(f"fast.csv: poll {i + 1} falls outside the five-second schedule")
    summary = []
    for i in range(6):
        group = polls[i:96:6]
        ages = [p.poll_s - p.reading_s for p in group]
        summary.append((group[0].poll_s-polls[0].poll_s, min(ages), max(ages),
                        sum(a >= 60 for a in ages), sum(a >= 90 for a in ages)))
    return summary


def chart():
    return _chart([load_polls(path) for path in FILES])


def _chart(captures):
    # Draw only observed ages. Connecting points could imply continuous visibility.
    series = [evaluate(polls) for polls in captures]
    # Keep both panels comparable even if a frozen reading exceeds 90 seconds.
    oldest = max(point["age"] for points in series for point in points)
    step = max(30, ((oldest + 89) // 90) * 30)

    def age_y(age):
        return 320 - 60 * age / step

    descriptions = []
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1060 414" '
           'role="img" aria-labelledby="title desc">',
           '<title id="title">How old was the timestamp at each poll?</title>',
           '<rect width="1060" height="414" rx="14" fill="#f5f3eb"/>',
           '<g font-family="Segoe UI, Arial, sans-serif" fill="#163b36">',
           '<text x="35" y="46" font-size="25" font-weight="700">Reading age at each poll</text>',
           '<text x="1020" y="45" text-anchor="end" font-size="16">RASPBERRY PI   /   TWO CAPTURES</text>']
    for i, points in enumerate(series):
        x0, width = [(82,190),(406,610)][i]
        start = points[0]["at"]
        span = points[-1]["at"]-start
        duration = f"{span} seconds" if span % 60 else f"{span//60} minutes"
        if span == 60:
            duration = "1 minute"
        label = f"{duration}  /  {len(points)} polls" if span else "1 poll"
        summary = f"{len(points)} polls over {duration}" if span else "1 poll at 0 seconds"
        peak = max(point["age"] for point in points)
        descriptions.append(f"{summary}. Oldest reading was {peak} seconds old.")
        svg.append(f'<text x="{x0}" y="94" font-size="19" font-weight="600">{label}</text>')
        for age in range(0, 3 * step + 1, step):
            y = round(age_y(age))
            svg.append(f'<text x="{x0-12}" y="{y+5}" font-size="15" text-anchor="end">{age} s</text>')
            stroke = "#ad5127" if age == 60 else "#bac7bd"
            svg.append(f'<path d="M{x0} {y} h{width}" stroke="{stroke}" stroke-dasharray="5 3"/>')
        for point in points:
            x = x0 + width * (point["at"] - start) / span if span else x0
            y = f'{age_y(point["age"]):.6g}'
            color = "#ad5127" if point["age"] >= 60 else "#117766"
            svg.append(f'<circle cx="{x:.2f}" cy="{y}" r="6" fill="{color}"/>')
        for t in sorted({0, span//2, span}):
            x = x0 + width * t / span if span else x0
            svg.append(f'<text x="{x}" y="346" text-anchor="middle" font-size="15">{t} s</text>')
    svg.append('<text x="35" y="389" font-size="17">Seconds since each run’s first poll. '
               'Orange marks readings at least 60 seconds old. No values inferred between polls.</text></g></svg>')
    svg.insert(2, '<desc id="desc">' + " ".join(descriptions) + "</desc>")
    return "\n".join(svg)+"\n"


if __name__ == "__main__":
    try:
        captures = [load_polls(path) for path in FILES]
        fast = load_polls(FOLDER / "fast.csv")
        offsets = _phases(fast)
        lines = []
        for path, polls in zip(FILES, captures):
            lines.append(f"{path.name} {_stats(polls)}")
            for limit in (60, 90):
                lines.append(f"  timer replay {_deadlines(polls, limit)}")
        lines.append(f"fast.csv {_stats(fast)}")
        lines.append("offset_s min_age_s max_age_s at60 at90")
        lines.extend(" ".join(map(str, row)) for row in offsets)
        (FOLDER / "windows.svg").write_text(_chart(captures), encoding="utf8", newline="\n")
    except (OSError, ValueError) as exc:
        raise SystemExit(str(exc)) from None
    print(*lines, sep="\n")
