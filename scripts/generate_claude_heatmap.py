#!/usr/bin/env python3
"""Generate a Claude Code token-usage heatmap SVG, matching the Cursor heatmap's look.

Data comes from the Claude Code transcripts on the local machine
(~/.claude/projects/**/*.jsonl), so this has to run there, not in GitHub Actions.
Only the per-day color level ends up in the SVG: no token counts, project names or
conversation content.

By default it covers the 53 weeks ending today; pass --year for a calendar year.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from generate_cursor_heatmap import (
    BG, DOT, FONT, GAP, LABEL, MONTH_LABEL, PAD_B, PAD_L, PAD_R, PAD_T, STEP,
    compute_thresholds, level_for, weeks_for_year,
)

LEVELS = ["#242424", "#3d2574", "#5b35b0", "#7f52e6", "#b194ff"]
TZ = timezone(timedelta(hours=8))  # days are counted in Asia/Hong_Kong time
USAGE_KEYS = (
    "input_tokens",
    "output_tokens",
    "cache_creation_input_tokens",
    "cache_read_input_tokens",
)


def daily_tokens(root: Path) -> dict[str, int]:
    """Total tokens (cache included) per day, counting each API response once."""
    responses: dict[tuple, tuple[str, int]] = {}
    for path in root.rglob("*.jsonl"):
        with path.open(encoding="utf-8", errors="replace") as lines:
            for line in lines:
                if '"usage"' not in line:
                    continue
                try:
                    entry = json.loads(line)
                except json.JSONDecodeError:
                    continue  # a session may be writing its last line right now
                if not isinstance(entry, dict) or entry.get("type") != "assistant":
                    continue
                message = entry.get("message") or {}
                usage = message.get("usage")
                stamp = entry.get("timestamp")
                if not usage or not stamp:
                    continue
                total = sum(usage.get(key) or 0 for key in USAGE_KEYS)
                # One response is logged once per content block, and again in resumed sessions.
                key = (message.get("id"), entry.get("requestId"))
                if key not in responses or total > responses[key][1]:
                    responses[key] = (stamp, total)

    counts: dict[str, int] = defaultdict(int)
    for stamp, total in responses.values():
        day = datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone(TZ).date()
        counts[day.isoformat()] += total
    return dict(counts)


def rolling_weeks(today: date) -> list[list[date | None]]:
    sunday = today - timedelta(days=(today.weekday() + 1) % 7)
    first = sunday - timedelta(weeks=52)
    days = [first + timedelta(days=offset) for offset in range(53 * 7)]
    return [[day if day <= today else None for day in days[i:i + 7]] for i in range(0, len(days), 7)]


def render_svg(counts: dict[str, int], weeks: list[list[date | None]], today: date, title: str) -> str:
    shown = [counts.get(day.isoformat(), 0) for week in weeks for day in week if day]
    thresholds = compute_thresholds(shown)
    radius = DOT / 2
    width = PAD_L + len(weeks) * STEP - GAP + PAD_R
    height = PAD_T + 7 * STEP - GAP + PAD_B

    cells: list[str] = []
    months: list[str] = []
    for week_index, week in enumerate(weeks):
        left = PAD_L + week_index * STEP
        for day_index, day in enumerate(week):
            if day is None:
                continue
            level = 0 if day > today else level_for(counts.get(day.isoformat(), 0), thresholds)
            cells.append(
                f'<circle cx="{left + radius:.1f}" cy="{PAD_T + day_index * STEP + radius:.1f}" '
                f'r="{radius}" fill="{LEVELS[level]}"/>'
            )
        first = next((day for day in week if day and day.day == 1), None)
        if first is None and week_index == 0 and week[0] and week[0].day <= 7:
            first = week[0]
        if first:
            months.append(
                f'<text x="{left:.1f}" y="14" font-family="{FONT}" font-size="10" '
                f'fill="{MONTH_LABEL}">{first.strftime("%b")[0]}</text>'
            )

    day_labels = "".join(
        f'<text x="18" y="{PAD_T + day_index * STEP + radius + 3.5:.1f}" text-anchor="end" '
        f'font-family="{FONT}" font-size="9" fill="{LABEL}">{label}</text>'
        for day_index, label in ((1, "M"), (3, "W"), (5, "F"))
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="{title}">\n'
        f'  <rect width="{width}" height="{height}" fill="{BG}"/>\n'
        f"  {''.join(months)}\n"
        f"  {day_labels}\n"
        f"  {''.join(cells)}\n"
        "</svg>\n"
    )


def main() -> None:
    config = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    parser = argparse.ArgumentParser(description="Generate a Claude Code token heatmap SVG.")
    parser.add_argument("--projects", type=Path, default=config / "projects")
    parser.add_argument("--year", type=int, help="calendar year instead of the last 53 weeks")
    parser.add_argument("--output", type=Path, default=Path("profile/claude-heatmap.svg"))
    args = parser.parse_args()

    counts = daily_tokens(args.projects)
    if not counts:
        raise SystemExit(f"No Claude Code usage found in {args.projects}")

    today = datetime.now(TZ).date()
    if args.year:
        weeks, period = weeks_for_year(args.year), f"in {args.year}"
    else:
        weeks, period = rolling_weeks(today), "in the last 53 weeks"
    svg = render_svg(counts, weeks, today, f"Claude Code token usage heatmap {period}")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(svg, encoding="utf-8")
    print(f"Wrote {args.output} ({len(counts)} active days)", file=sys.stderr)


if __name__ == "__main__":
    main()
