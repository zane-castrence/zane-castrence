#!/usr/bin/env python3
"""Generate an ultra-lightweight animated Matrix GitHub contribution heatmap SVG.

Engineered for minimal browser CPU & memory usage inside GitHub README <img>:
- Zero SVG <filter> / Gaussian blur (no per-frame CPU blur repaints)
- Zero will-change GPU layer bloat
- Zero 60fps continuous animations; all Matrix rain columns share one
  quantized 8-FPS stepped clock (steps(24, end) over 3s = 8 repaints/sec)
- Only non-zero contribution cells are emitted as <rect> elements
- Each Matrix rain stream is a single <rect> using a shared stepped gradient
- Entire 26x14 1px architectural grid mesh is a single <path> element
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

LEVEL_COLORS = [
    "#15181D",  # 0: empty cell (grid background)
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


def det_int(seed_str: str, mod: int) -> int:
    """Deterministic integer in [0, mod) from a string seed."""
    digest = hashlib.sha256(seed_str.encode("utf-8")).digest()
    return int.from_bytes(digest[:4], "big") % mod


def build_svg(calendar: dict, username: str) -> str:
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

    # Tight outer frame (no heavy drop-shadow filter padding needed)
    win_x, win_y = 30, 8
    win_w = 860
    header_h = 46
    radius = 14

    # Sharp flush grid: 30x30px cells, 0px gap, 0px corner radius, 1px hairline mesh
    cell = 30
    grid_w = cols * cell  # 780px
    grid_h = rows * cell  # 420px

    grid_x0 = win_x + (win_w - grid_w) // 2  # 70px
    month_y = win_y + header_h + 24          # 78px
    grid_y0 = month_y + 12                   # 90px

    footer_y = grid_y0 + grid_h + 28
    win_h = (footer_y + 22) - win_y
    view_w = 920
    view_h = win_h + 16

    # Emit ONLY non-zero contribution cells (empty cells use the single #15181D grid backdrop)
    # Plus lightweight static inner-box paths (1 <path> per level) so contributed days stand out cleanly
    col_activity = [0] * cols
    active_rects: list[str] = []
    inner_paths: dict[int, list[str]] = {1: [], 2: [], 3: [], 4: []}
    month_markers: list[tuple[int, str]] = []
    seen_months: set[tuple[int, int]] = set()

    for idx, day in enumerate(days):
        c = idx // rows
        r = idx % rows
        lvl = LEVEL_INDEX.get(day["contributionLevel"], 0)
        col_activity[c] += day["contributionCount"]

        if lvl > 0:
            x = grid_x0 + c * cell
            y = grid_y0 + r * cell
            active_rects.append(f'<rect x="{x}" y="{y}" width="30" height="30" class="l{lvl}"/>')
            # Lightweight 10x10 centered inner square (drawn via 1 combined <path> per level)
            inner_paths[lvl].append(f"M{x + 10} {y + 10}h10v10h-10z")

        if day["date"]:
            dt = datetime.strptime(day["date"], "%Y-%m-%d")
            key = (dt.year, dt.month)
            # Label column 0 with its starting month, and every subsequent month on the
            # column containing the 1st of that month (matches GitHub's own graph).
            if (idx == 0 or dt.day == 1) and key not in seen_months:
                seen_months.add(key)
                if month_markers and (c - month_markers[-1][0]) < 2:
                    # Keep the newer month label if col 0 only had a sliver of the prior year's month
                    if month_markers[-1][0] == 0:
                        month_markers[-1] = (c, MONTH_NAMES[dt.month - 1])
                else:
                    month_markers.append((c, MONTH_NAMES[dt.month - 1]))

    inner_box_els = "".join(
        f'<path d="{"".join(cmds)}" class="i{lvl}"/>'
        for lvl, cmds in inner_paths.items()
        if cmds
    )

    # Synchronized 8-FPS Matrix rain:
    # - 6-cell (180px) stepped gradient strip per column
    # - Travels 24 steps (720px) in 3.0s -> snappy 0.125s (8 FPS) tick across ALL columns
    # - Quantized negative delays (multiples of 0.125s) keep every column locked to one clock
    rain_steps = 24
    tick_s = 0.125
    dur_s = rain_steps * tick_s  # 3.0s
    travel_px = rain_steps * cell  # 720px
    trail_h = 6 * cell  # 180px

    rain_rects: list[str] = []
    for c in range(cols):
        if col_activity[c] == 0 and det_int(f"{username}-skip-{c}", 5) == 0:
            continue
        x = grid_x0 + c * cell
        step_offset = det_int(f"{username}-phase-{c}", rain_steps)
        delay_s = -(step_offset * tick_s)
        grad_id = "rain-hi" if col_activity[c] > 0 else "rain-lo"
        rain_rects.append(
            f'<rect x="{x}" y="{grid_y0 - trail_h}" width="30" height="{trail_h}" '
            f'fill="url(#{grad_id})" class="drop" style="animation-delay:{delay_s:.3f}s"/>'
        )

    # Single combined <path> for the entire crisp 1px grid mesh (1 DOM node instead of 42)
    path_cmds: list[str] = []
    for c in range(cols + 1):
        gx = grid_x0 + c * cell
        path_cmds.append(f"M{gx} {grid_y0}v{grid_h}")
    for r in range(rows + 1):
        gy = grid_y0 + r * cell
        path_cmds.append(f"M{grid_x0} {gy}h{grid_w}")
    mesh_d = "".join(path_cmds)

    month_texts = "".join(
        f'<text x="{grid_x0 + c * cell}" y="{month_y}" class="meta">{label}</text>'
        for c, label in month_markers
    )

    legend_x = grid_x0 + grid_w - 138
    legend_sq_y = footer_y - 10
    legend_swatches = "".join(
        f'<rect x="{legend_x + 38 + i * 12}" y="{legend_sq_y}" width="12" height="12" '
        f'fill="{LEVEL_COLORS[i]}" stroke="#2A313C" stroke-width="1" shape-rendering="crispEdges"/>'
        for i in range(5)
    )

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {view_w} {view_h}" width="{view_w}" height="{view_h}" role="img" aria-label="{username} GitHub contribution matrix">
  <defs>
    <clipPath id="card-clip">
      <rect x="{win_x}" y="{win_y}" width="{win_w}" height="{win_h}" rx="{radius}"/>
    </clipPath>
    <clipPath id="grid-clip">
      <rect x="{grid_x0}" y="{grid_y0}" width="{grid_w}" height="{grid_h}"/>
    </clipPath>
    <linearGradient id="hdr-grad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#2D3034"/>
      <stop offset="100%" stop-color="#25272A"/>
    </linearGradient>
    <linearGradient id="rain-hi" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#0B1D3A" stop-opacity="0.14"/>
      <stop offset="16.6%" stop-color="#0B1D3A" stop-opacity="0.14"/>
      <stop offset="16.7%" stop-color="#163661" stop-opacity="0.28"/>
      <stop offset="33.3%" stop-color="#163661" stop-opacity="0.28"/>
      <stop offset="33.4%" stop-color="#28548A" stop-opacity="0.46"/>
      <stop offset="50%" stop-color="#28548A" stop-opacity="0.46"/>
      <stop offset="50.1%" stop-color="#4A7FB5" stop-opacity="0.64"/>
      <stop offset="66.6%" stop-color="#4A7FB5" stop-opacity="0.64"/>
      <stop offset="66.7%" stop-color="#6CA8E3" stop-opacity="0.80"/>
      <stop offset="83.3%" stop-color="#6CA8E3" stop-opacity="0.80"/>
      <stop offset="83.4%" stop-color="#B8DCFF" stop-opacity="0.92"/>
      <stop offset="100%" stop-color="#B8DCFF" stop-opacity="0.92"/>
    </linearGradient>
    <linearGradient id="rain-lo" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#0B1D3A" stop-opacity="0.10"/>
      <stop offset="16.6%" stop-color="#0B1D3A" stop-opacity="0.10"/>
      <stop offset="16.7%" stop-color="#163661" stop-opacity="0.20"/>
      <stop offset="33.3%" stop-color="#163661" stop-opacity="0.20"/>
      <stop offset="33.4%" stop-color="#28548A" stop-opacity="0.34"/>
      <stop offset="50%" stop-color="#28548A" stop-opacity="0.34"/>
      <stop offset="50.1%" stop-color="#4A7FB5" stop-opacity="0.50"/>
      <stop offset="66.6%" stop-color="#4A7FB5" stop-opacity="0.50"/>
      <stop offset="66.7%" stop-color="#6CA8E3" stop-opacity="0.64"/>
      <stop offset="83.3%" stop-color="#6CA8E3" stop-opacity="0.64"/>
      <stop offset="83.4%" stop-color="#A8D2FA" stop-opacity="0.78"/>
      <stop offset="100%" stop-color="#A8D2FA" stop-opacity="0.78"/>
    </linearGradient>
    <style>
      .title{{font-family:"SF Mono",ui-monospace,Menlo,Consolas,monospace;font-size:13px;font-weight:600;fill:#C9CDD2;letter-spacing:.4px}}
      .stat{{font-family:"SF Mono",ui-monospace,Menlo,Consolas,monospace;font-size:12.5px;fill:#8B939E}}
      .num{{fill:#E8E4DA;font-weight:700}}
      .meta{{font-family:"SF Mono",ui-monospace,Menlo,Consolas,monospace;font-size:11px;fill:#6E7785;letter-spacing:.6px}}
      .l1{{fill:#122B49}}.l2{{fill:#245080}}.l3{{fill:#4A7FB5}}.l4{{fill:#7AB8F5}}
      .i1{{fill:#254F80}}.i2{{fill:#457DB5}}.i3{{fill:#8EC2F0}}.i4{{fill:#E8E4DA}}
      @keyframes fall{{0%{{transform:translateY(0)}}100%{{transform:translateY({travel_px}px)}}}}
      .drop{{animation:fall {dur_s:.2f}s steps({rain_steps},end) infinite}}
    </style>
  </defs>

  <g clip-path="url(#card-clip)">
    <rect x="{win_x}" y="{win_y}" width="{win_w}" height="{win_h}" fill="#1A1B1E"/>
    <rect x="{win_x}" y="{win_y}" width="{win_w}" height="{header_h}" fill="url(#hdr-grad)"/>
    <line x1="{win_x}" y1="{win_y + header_h}" x2="{win_x + win_w}" y2="{win_y + header_h}" stroke="#121315" stroke-width="1"/>

    <circle cx="{grid_x0 + 6}" cy="{win_y + header_h // 2}" r="4.5" fill="#4A7FB5"/>
    <text x="{grid_x0 + 20}" y="{win_y + header_h // 2 + 4.5}" class="title">CONTRIBUTION MATRIX</text>
    <text x="{grid_x0 + grid_w}" y="{win_y + header_h // 2 + 4.5}" text-anchor="end" class="stat"><tspan class="num">{total_contribs}</tspan> contributions · <tspan class="num">{active_days}</tspan> active days · past 364d</text>

    {month_texts}

    <!-- Single empty-grid backdrop + only active contribution tiles -->
    <rect x="{grid_x0}" y="{grid_y0}" width="{grid_w}" height="{grid_h}" fill="#15181D"/>
    <g>{"".join(active_rects)}</g>

    <!-- Ultra-light synchronized 8-FPS Matrix rain (flat cells, no inner boxes) -->
    <g clip-path="url(#grid-clip)">{"".join(rain_rects)}</g>

    <!-- Lightweight static inner boxes on contributed cells (1 path per level) -->
    <g>{inner_box_els}</g>

    <!-- Single-path crisp 1px architectural grid outline -->
    <path d="{mesh_d}" fill="none" stroke="#242A33" stroke-width="1" shape-rendering="crispEdges"/>

    <text x="{grid_x0}" y="{footer_y}" class="meta">26 × 14 GRID · 1 CELL = 1 DAY · UPDATED DAILY</text>
    <text x="{legend_x}" y="{footer_y}" class="meta">Less</text>
    {legend_swatches}
    <text x="{legend_x + 108}" y="{footer_y}" class="meta">More</text>
  </g>

  <rect x="{win_x + 0.5}" y="{win_y + 0.5}" width="{win_w - 1}" height="{win_h - 1}" rx="{radius}" fill="none" stroke="rgba(255,255,255,0.14)" stroke-width="1"/>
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
