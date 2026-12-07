#!/usr/bin/env python3
"""Generate an animated big-grid Matrix-style GitHub contribution heatmap SVG.

Fetches the past year of GitHub contributions via GitHub's GraphQL API (using
GITHUB_TOKEN or a local JSON file) and renders a sharp, flush 26x14 (364-day)
architectural heatmap grid (30x30px cells, 0px radius, 1px hairline grid mesh)
with discrete cell-stepped Matrix digital rain streams styled in the Aire
palette (#0B1D3A, #4A7FB5, #E8E4DA).

Pure SVG + CSS @keyframes (zero JavaScript), compatible with GitHub README <img>.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import urllib.request
from datetime import datetime
from pathlib import Path

GRAPHQL_QUERY = """
query($login: String!) {
  user(login: $login) {
    contributionsCollection {
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            date
            contributionCount
            contributionLevel
          }
        }
      }
    }
  }
}
"""

LEVEL_INDEX = {
    "NONE": 0,
    "FIRST_QUARTILE": 1,
    "SECOND_QUARTILE": 2,
    "THIRD_QUARTILE": 3,
    "FOURTH_QUARTILE": 4,
}

# Base tile fill per contribution level (Aire palette on dark terminal surface)
LEVEL_COLORS = [
    "#15181D",  # 0: empty cell
    "#122B49",  # 1: first quartile
    "#245080",  # 2: second quartile
    "#4A7FB5",  # 3: third quartile (Aire signature blue)
    "#7AB8F5",  # 4: fourth quartile (Aire luminous sky)
]

MONTH_NAMES = [
    "JAN", "FEB", "MAR", "APR", "MAY", "JUN",
    "JUL", "AUG", "SEP", "OCT", "NOV", "DEC",
]


def fetch_contributions(username: str, token: str) -> dict:
    """Query GitHub GraphQL API for the user's contribution calendar."""
    payload = json.dumps({
        "query": GRAPHQL_QUERY,
        "variables": {"login": username},
    }).encode("utf-8")

    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "zane-castrence-contribution-matrix",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    if "errors" in data:
        raise RuntimeError(f"GitHub GraphQL error: {data['errors']}")
    return data["data"]["user"]["contributionsCollection"]["contributionCalendar"]


def det_rand(seed_str: str) -> float:
    """Deterministic float in [0, 1) from a string seed."""
    digest = hashlib.sha256(seed_str.encode("utf-8")).digest()
    return int.from_bytes(digest[:4], "big") / (2**32)


def build_svg(calendar: dict, username: str) -> str:
    # Flatten chronological days and take the most recent 364 days (26 cols x 14 rows)
    all_days = [
        day
        for week in calendar["weeks"]
        for day in week["contributionDays"]
    ]
    days = all_days[-364:]
    while len(days) < 364:
        days.insert(0, {"date": "", "contributionCount": 0, "contributionLevel": "NONE"})

    total_contribs = calendar.get("totalContributions", sum(d["contributionCount"] for d in days))
    active_days = sum(1 for d in days if d["contributionCount"] > 0)

    cols = 26
    rows = 14

    # Layout matching terminal-card.svg (width=920, window=860 centered at x=30)
    view_w = 920
    win_x = 30
    win_y = 20
    win_w = 860
    header_h = 46
    radius = 14

    # Sharp flush grid: 30x30px cells, 0px gap, 0px corner radius, 1px hairline mesh
    cell = 30.0
    pitch = 30.0
    grid_w = cols * cell  # 780.0px
    grid_h = rows * cell  # 420.0px

    grid_x0 = win_x + (win_w - grid_w) / 2.0  # 70.0px
    month_y = win_y + header_h + 24.0         # 90.0px
    grid_y0 = month_y + 12.0                  # 102.0px

    footer_y = grid_y0 + grid_h + 28.0
    win_h = int(round((footer_y + 22.0) - win_y))
    view_h = win_h + 44

    # Map days column-major (each column = 14 consecutive days = 2 weeks)
    # col 0 = oldest 14 days, col 25 = most recent 14 days
    col_activity = [0] * cols
    base_rects: list[str] = []
    highlight_overlays: list[str] = []
    month_markers: list[tuple[int, str]] = []
    seen_months: set[tuple[int, int]] = set()

    for idx, day in enumerate(days):
        c = idx // rows
        r = idx % rows
        lvl = LEVEL_INDEX.get(day["contributionLevel"], 0)
        col_activity[c] += day["contributionCount"]

        x = grid_x0 + c * pitch
        y = grid_y0 + r * pitch

        base_rects.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="30" height="30" class="l{lvl}"/>')

        if lvl >= 3:
            pip_color = "#E8E4DA" if lvl == 4 else "#C8E4FF"
            cls = ' class="peak-glow"' if lvl == 4 else ""
            highlight_overlays.append(
                f'<rect x="{x + 13:.1f}" y="{y + 13:.1f}" width="4" height="4" fill="{pip_color}" fill-opacity="0.82"{cls}/>'
            )

        if r == 0 and day["date"]:
            dt = datetime.strptime(day["date"], "%Y-%m-%d")
            key = (dt.year, dt.month)
            if key not in seen_months:
                seen_months.add(key)
                if not month_markers or (c - month_markers[-1][0]) >= 2:
                    month_markers.append((c, MONTH_NAMES[dt.month - 1]))

    # Discrete cell-stepped Matrix rain columns clipped cleanly to the 780x420 matrix box
    rain_css: list[str] = []
    rain_groups: list[str] = []

    trail_palette = [
        ("#C4E2FF", 0.92),
        ("#6CA8E3", 0.78),
        ("#4A7FB5", 0.62),
        ("#2E5E94", 0.45),
        ("#1B3E6B", 0.30),
        ("#102749", 0.18),
        ("#0B1D3A", 0.10),
    ]

    for c in range(cols):
        x = grid_x0 + c * pitch
        r1 = det_rand(f"{username}-col-{c}-a")
        r2 = det_rand(f"{username}-col-{c}-b")
        r3 = det_rand(f"{username}-col-{c}-c")

        has_activity = col_activity[c] > 0
        trail_len = 5 + int(r1 * 3)
        pause_rows = 4 + int(r2 * 8)
        total_steps = rows + trail_len + pause_rows
        travel_px = total_steps * pitch

        base_dur = 3.2 + r3 * 2.8
        if has_activity:
            base_dur *= 0.88
        delay = -r1 * base_dur

        stream_op = 0.94 if has_activity else 0.72

        rain_css.append(
            f"@keyframes d{c}{{0%{{transform:translateY(0)}}100%{{transform:translateY({travel_px:.1f}px)}}}}"
            f".s{c}{{animation:d{c} {base_dur:.2f}s steps({total_steps},end) {delay:.2f}s infinite;will-change:transform}}"
        )

        blocks: list[str] = []
        for t_idx in range(trail_len):
            color, op = trail_palette[t_idx]
            by = grid_y0 - (t_idx + 1) * pitch
            eff_op = op * stream_op
            blocks.append(
                f'<rect x="{x:.1f}" y="{by:.1f}" width="30" height="30" fill="{color}" fill-opacity="{eff_op:.2f}"/>'
            )
            if t_idx == 0:
                blocks.append(
                    f'<rect x="{x + 8:.1f}" y="{by + 8:.1f}" width="14" height="14" fill="#E8E4DA" fill-opacity="{0.88 * stream_op:.2f}"/>'
                )

        rain_groups.append(f'<g class="s{c}">' + "".join(blocks) + "</g>")

        if c % 3 == 1:
            sec_trail = 4
            sec_steps = rows + sec_trail + 10
            sec_travel = sec_steps * pitch
            sec_dur = base_dur * 1.35
            sec_delay = -(r2 * sec_dur)
            rain_css.append(
                f"@keyframes e{c}{{0%{{transform:translateY(0)}}100%{{transform:translateY({sec_travel:.1f}px)}}}}"
                f".t{c}{{animation:e{c} {sec_dur:.2f}s steps({sec_steps},end) {sec_delay:.2f}s infinite;will-change:transform}}"
            )
            sec_blocks: list[str] = []
            for t_idx in range(sec_trail):
                color, op = trail_palette[t_idx]
                by = grid_y0 - (t_idx + 1) * pitch
                sec_blocks.append(
                    f'<rect x="{x:.1f}" y="{by:.1f}" width="30" height="30" fill="{color}" fill-opacity="{op * 0.50:.2f}"/>'
                )
            rain_groups.append(f'<g class="t{c}">' + "".join(sec_blocks) + "</g>")

    # Crisp 1px architectural hairline grid mesh over the cells & rain
    grid_lines: list[str] = []
    for c in range(cols + 1):
        gx = grid_x0 + c * pitch
        grid_lines.append(f'<line x1="{gx:.1f}" y1="{grid_y0:.1f}" x2="{gx:.1f}" y2="{grid_y0 + grid_h:.1f}"/>')
    for r in range(rows + 1):
        gy = grid_y0 + r * pitch
        grid_lines.append(f'<line x1="{grid_x0:.1f}" y1="{gy:.1f}" x2="{grid_x0 + grid_w:.1f}" y2="{gy:.1f}"/>')

    # Month labels cleanly aligned above the grid across all 26 columns
    month_texts = "\n    ".join(
        f'<text x="{grid_x0 + c * pitch:.1f}" y="{month_y:.1f}" class="meta-dim">{label}</text>'
        for c, label in month_markers
    )

    # Sharp flush legend on bottom right
    legend_x = grid_x0 + grid_w - 138
    legend_sq_y = footer_y - 10.5
    legend_swatches = "\n    ".join(
        f'<rect x="{legend_x + 38 + i * 12:.1f}" y="{legend_sq_y:.1f}" width="12" height="12" fill="{LEVEL_COLORS[i]}" stroke="#2A313C" stroke-width="1" shape-rendering="crispEdges"/>'
        for i in range(5)
    )

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {view_w} {view_h}" width="{view_w}" height="{view_h}" role="img" aria-label="{username} GitHub contribution matrix">
  <defs>
    <filter id="card-shadow" x="-8%" y="-8%" width="116%" height="122%">
      <feDropShadow dx="0" dy="14" stdDeviation="16" flood-color="#000000" flood-opacity="0.45"/>
    </filter>
    <clipPath id="card-clip">
      <rect x="{win_x}" y="{win_y}" width="{win_w}" height="{win_h}" rx="{radius}" ry="{radius}"/>
    </clipPath>
    <clipPath id="grid-box-clip">
      <rect x="{grid_x0:.1f}" y="{grid_y0:.1f}" width="{grid_w:.1f}" height="{grid_h:.1f}"/>
    </clipPath>
    <linearGradient id="hdr-grad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#2D3034"/>
      <stop offset="100%" stop-color="#25272A"/>
    </linearGradient>
    <style>
      .hdr-title {{
        font-family: "SF Mono", ui-monospace, Menlo, Monaco, Consolas, "Liberation Mono", monospace;
        font-size: 13px;
        font-weight: 600;
        fill: #C9CDD2;
        letter-spacing: 0.4px;
      }}
      .hdr-stat {{
        font-family: "SF Mono", ui-monospace, Menlo, Monaco, Consolas, "Liberation Mono", monospace;
        font-size: 12.5px;
        font-weight: 500;
        fill: #8B939E;
      }}
      .hdr-num {{
        fill: #E8E4DA;
        font-weight: 700;
      }}
      .meta-dim {{
        font-family: "SF Mono", ui-monospace, Menlo, Monaco, Consolas, "Liberation Mono", monospace;
        font-size: 11px;
        font-weight: 500;
        fill: #6E7785;
        letter-spacing: 0.6px;
      }}
      .l0 {{ fill: #15181D; }}
      .l1 {{ fill: #122B49; }}
      .l2 {{ fill: #245080; }}
      .l3 {{ fill: #4A7FB5; }}
      .l4 {{ fill: #7AB8F5; }}
      .mesh {{ stroke: #242A33; stroke-width: 1; shape-rendering: crispEdges; }}
      @keyframes pulse-dot {{
        0%, 100% {{ opacity: 1; }}
        50% {{ opacity: 0.35; }}
      }}
      .live-dot {{
        animation: pulse-dot 2.6s ease-in-out infinite;
      }}
      @keyframes peak-breathe {{
        0%, 100% {{ opacity: 0.95; }}
        50% {{ opacity: 0.45; }}
      }}
      .peak-glow {{
        animation: peak-breathe 3.2s ease-in-out infinite;
      }}
      {" ".join(rain_css)}
    </style>
  </defs>

  <!-- Outer card shadow -->
  <rect x="{win_x}" y="{win_y}" width="{win_w}" height="{win_h}" rx="{radius}" ry="{radius}" fill="#1E1E1E" filter="url(#card-shadow)"/>

  <!-- Card interior -->
  <g clip-path="url(#card-clip)">
    <!-- Background matching terminal card -->
    <rect x="{win_x}" y="{win_y}" width="{win_w}" height="{win_h}" fill="#1A1B1E"/>

    <!-- Minimal top bar -->
    <rect x="{win_x}" y="{win_y}" width="{win_w}" height="{header_h}" fill="url(#hdr-grad)"/>
    <line x1="{win_x}" y1="{win_y + header_h}" x2="{win_x + win_w}" y2="{win_y + header_h}" stroke="#121315" stroke-width="1"/>

    <!-- Left header status -->
    <circle cx="{grid_x0 + 6:.1f}" cy="{win_y + header_h / 2:.1f}" r="4.5" fill="#4A7FB5" class="live-dot"/>
    <text x="{grid_x0 + 20:.1f}" y="{win_y + header_h / 2 + 4.5:.1f}" class="hdr-title">CONTRIBUTION MATRIX</text>

    <!-- Right header stats -->
    <text x="{grid_x0 + grid_w:.1f}" y="{win_y + header_h / 2 + 4.5:.1f}" text-anchor="end" class="hdr-stat">
      <tspan class="hdr-num">{total_contribs}</tspan> contributions · <tspan class="hdr-num">{active_days}</tspan> active days · past 364d
    </text>

    <!-- Month markers cleanly aligned above the grid -->
    {month_texts}

    <!-- Layer 1: Real GitHub contribution heatmap tiles (26x14 sharp flush grid) -->
    <g id="heatmap-base">
      {"".join(base_rects)}
    </g>

    <!-- Layer 2: Discrete cell-stepped Matrix falling rain clipped to the 780x420 matrix -->
    <g id="matrix-rain" clip-path="url(#grid-box-clip)">
      {"".join(rain_groups)}
    </g>

    <!-- Layer 3: Crisp active-day inner cores above rain -->
    <g id="heatmap-highlights">
      {"".join(highlight_overlays)}
    </g>

    <!-- Layer 4: Crisp 1px architectural grid outline -->
    <g id="grid-mesh" class="mesh">
      {"".join(grid_lines)}
    </g>

    <!-- Footer: Grid key & Aire legend -->
    <text x="{grid_x0:.1f}" y="{footer_y:.1f}" class="meta-dim">26 × 14 GRID · 1 CELL = 1 DAY · UPDATED DAILY</text>

    <text x="{legend_x:.1f}" y="{footer_y:.1f}" class="meta-dim">Less</text>
    {legend_swatches}
    <text x="{legend_x + 108:.1f}" y="{footer_y:.1f}" class="meta-dim">More</text>
  </g>

  <!-- Crisp 1px window border highlight -->
  <rect x="{win_x + 0.5}" y="{win_y + 0.5}" width="{win_w - 1}" height="{win_h - 1}" rx="{radius}" ry="{radius}" fill="none" stroke="rgba(255,255,255,0.14)" stroke-width="1"/>
</svg>
'''


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate Matrix contribution heatmap SVG.")
    parser.add_argument("--username", default=os.environ.get("GITHUB_USERNAME", "zane-castrence"))
    parser.add_argument(
        "--output",
        default=str(Path(__file__).resolve().parent.parent / "assets" / "contribution-matrix.svg"),
    )
    parser.add_argument(
        "--data-json",
        help="Optional path to pre-fetched GraphQL JSON response (for offline/local runs).",
    )
    args = parser.parse_args()

    if args.data_json:
        raw = json.loads(Path(args.data_json).read_text(encoding="utf-8"))
        if "data" in raw:
            calendar = raw["data"]["user"]["contributionsCollection"]["contributionCalendar"]
        else:
            calendar = raw
    else:
        token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
        if not token:
            print("Error: set GITHUB_TOKEN (or pass --data-json).", file=sys.stderr)
            sys.exit(1)
        calendar = fetch_contributions(args.username, token)

    svg = build_svg(calendar, args.username)
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(svg, encoding="utf-8")
    print(f"Wrote {out_path} ({len(svg):,} bytes)")


if __name__ == "__main__":
    main()
