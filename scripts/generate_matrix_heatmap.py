#!/usr/bin/env python3
"""Generate a low-CPU Matrix GitHub contribution heatmap SVG.

Engineered for fast loading and zero idle CPU/battery use inside GitHub README <img>:
- Zero SVG <filter> / Gaussian blur and zero full-card rounded clip mask
- All active contribution cells combined into at most 4 <path> elements (1 per level)
- All contributed inner highlights combined into at most 4 <path> elements (1 per level)
- Entire 26x14 1px architectural grid mesh emitted as a single <path>
- Single finite quantized Matrix arrival sweep (18 grid-aligned 30px steps over 3.6s)
  that settles at each column's deterministic resting position, dropping idle repaints
  and CPU/GPU work to zero
- Respects prefers-reduced-motion: reduce (disables animation immediately)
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

    win_x, win_y = 30, 8
    win_w = 860
    header_h = 46
    radius = 14

    # Sharp flush grid: 30x30px cells, 0px gap, 1px hairline mesh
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

    # Combine active contribution tiles & inner highlights into 1 <path> per level (<= 8 nodes total)
    col_activity = [0] * cols
    cell_paths: dict[int, list[str]] = {1: [], 2: [], 3: [], 4: []}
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
            cell_paths[lvl].append(f"M{x} {y}h{cell}v{cell}h-{cell}z")
            inner_paths[lvl].append(f"M{x + 10} {y + 10}h10v10h-10z")

        if day["date"]:
            dt = datetime.strptime(day["date"], "%Y-%m-%d")
            key = (dt.year, dt.month)
            if (idx == 0 or dt.day == 1) and key not in seen_months:
                seen_months.add(key)
                if month_markers and (c - month_markers[-1][0]) < 2:
                    if month_markers[-1][0] == 0:
                        month_markers[-1] = (c, MONTH_NAMES[dt.month - 1])
                else:
                    month_markers.append((c, MONTH_NAMES[dt.month - 1]))

    active_tile_els = "".join(
        f'<path d="{"".join(cmds)}" class="l{lvl}"/>'
        for lvl, cmds in cell_paths.items()
        if cmds
    )
    inner_box_els = "".join(
        f'<path d="{"".join(cmds)}" class="i{lvl}"/>'
        for lvl, cmds in inner_paths.items()
        if cmds
    )

    # Finite quantized Matrix rain arrival sweep:
    # - 6-cell (180px) stepped gradient strip per visible column
    # - Placed directly at its deterministic resting y inside the grid so the settled
    #   frame (and prefers-reduced-motion / static viewers) keeps the Matrix composition
    # - Sweeps 18 grid-aligned 30px steps (540px) over 3.6s (5 FPS), then stops cleanly
    #   so steady-state idle CPU, repaints, and raster tasks drop to zero
    rain_phases = 24
    sweep_steps = 18
    sweep_px = sweep_steps * cell  # 540px
    sweep_dur_s = 3.6
    trail_h = 6 * cell  # 180px

    rain_rects: list[str] = []
    for c in range(cols):
        if col_activity[c] == 0 and det_int(f"{username}-skip-{c}", 5) == 0:
            continue
        step_offset = det_int(f"{username}-phase-{c}", rain_phases)
        rest_y = (grid_y0 - trail_h) + step_offset * cell
        # Skip columns whose resting trail lies completely outside the visible grid
        if rest_y + trail_h <= grid_y0 or rest_y >= grid_y0 + grid_h:
            continue
        x = grid_x0 + c * cell
        grad_id = "rh" if col_activity[c] > 0 else "rl"
        rain_rects.append(
            f'<rect x="{x}" y="{rest_y}" width="{cell}" height="{trail_h}" fill="url(#{grad_id})" class="d"/>'
        )

    # Single combined <path> for the crisp 1px architectural grid mesh
    path_cmds: list[str] = []
    for c in range(cols + 1):
        gx = grid_x0 + c * cell
        path_cmds.append(f"M{gx} {grid_y0}v{grid_h}")
    for r in range(rows + 1):
        gy = grid_y0 + r * cell
        path_cmds.append(f"M{grid_x0} {gy}h{grid_w}")
    mesh_d = "".join(path_cmds)

    month_texts = "".join(
        f'<text x="{grid_x0 + c * cell}" y="{month_y}" class="m">{label}</text>'
        for c, label in month_markers
    )

    legend_x = grid_x0 + grid_w - 138
    legend_sq_y = footer_y - 10
    legend_classes = ("l0 sw", "l1 sw", "l2 sw", "l3 sw", "l4 sw")
    legend_swatches = "".join(
        f'<rect x="{legend_x + 38 + i * 12}" y="{legend_sq_y}" width="12" height="12" class="{legend_classes[i]}"/>'
        for i in range(5)
    )

    # Top-rounded header path avoids wrapping the entire card in a rounded clipPath mask
    hdr_path = (
        f"M{win_x + radius} {win_y}h{win_w - 2 * radius}"
        f"a{radius} {radius} 0 0 1 {radius} {radius}"
        f"v{header_h - radius}H{win_x}V{win_y + radius}"
        f"A{radius} {radius} 0 0 1 {win_x + radius} {win_y}Z"
    )

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {view_w} {view_h}" '
        f'width="{view_w}" height="{view_h}" role="img" aria-label="{username} GitHub contribution matrix">'
        '<defs>'
        f'<clipPath id="gc"><rect x="{grid_x0}" y="{grid_y0}" width="{grid_w}" height="{grid_h}"/></clipPath>'
        '<linearGradient id="hg" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0%" stop-color="#2D3034"/><stop offset="100%" stop-color="#25272A"/>'
        '</linearGradient>'
        '<linearGradient id="rh" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0%" stop-color="#0B1D3A" stop-opacity=".14"/><stop offset="16.6%" stop-color="#0B1D3A" stop-opacity=".14"/>'
        '<stop offset="16.7%" stop-color="#163661" stop-opacity=".28"/><stop offset="33.3%" stop-color="#163661" stop-opacity=".28"/>'
        '<stop offset="33.4%" stop-color="#28548A" stop-opacity=".46"/><stop offset="50%" stop-color="#28548A" stop-opacity=".46"/>'
        '<stop offset="50.1%" stop-color="#4A7FB5" stop-opacity=".64"/><stop offset="66.6%" stop-color="#4A7FB5" stop-opacity=".64"/>'
        '<stop offset="66.7%" stop-color="#6CA8E3" stop-opacity=".8"/><stop offset="83.3%" stop-color="#6CA8E3" stop-opacity=".8"/>'
        '<stop offset="83.4%" stop-color="#B8DCFF" stop-opacity=".92"/><stop offset="100%" stop-color="#B8DCFF" stop-opacity=".92"/>'
        '</linearGradient>'
        '<linearGradient id="rl" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0%" stop-color="#0B1D3A" stop-opacity=".1"/><stop offset="16.6%" stop-color="#0B1D3A" stop-opacity=".1"/>'
        '<stop offset="16.7%" stop-color="#163661" stop-opacity=".2"/><stop offset="33.3%" stop-color="#163661" stop-opacity=".2"/>'
        '<stop offset="33.4%" stop-color="#28548A" stop-opacity=".34"/><stop offset="50%" stop-color="#28548A" stop-opacity=".34"/>'
        '<stop offset="50.1%" stop-color="#4A7FB5" stop-opacity=".5"/><stop offset="66.6%" stop-color="#4A7FB5" stop-opacity=".5"/>'
        '<stop offset="66.7%" stop-color="#6CA8E3" stop-opacity=".64"/><stop offset="83.3%" stop-color="#6CA8E3" stop-opacity=".64"/>'
        '<stop offset="83.4%" stop-color="#A8D2FA" stop-opacity=".78"/><stop offset="100%" stop-color="#A8D2FA" stop-opacity=".78"/>'
        '</linearGradient>'
        '<style>'
        '.t,.s,.m{font-family:"SF Mono",ui-monospace,Menlo,Consolas,monospace}'
        '.t{font-size:13px;font-weight:600;fill:#C9CDD2;letter-spacing:.4px}'
        '.s{font-size:12.5px;fill:#8B939E}.n{fill:#E8E4DA;font-weight:700}'
        '.m{font-size:11px;fill:#6E7785;letter-spacing:.6px}'
        f'.l0{{fill:{LEVEL_COLORS[0]}}}.l1{{fill:{LEVEL_COLORS[1]}}}.l2{{fill:{LEVEL_COLORS[2]}}}.l3{{fill:{LEVEL_COLORS[3]}}}.l4{{fill:{LEVEL_COLORS[4]}}}'
        '.i1{fill:#254F80}.i2{fill:#457DB5}.i3{fill:#8EC2F0}.i4{fill:#E8E4DA}'
        '.sw{stroke:#2A313C;stroke-width:1;shape-rendering:crispEdges}'
        f'@keyframes f{{0%{{transform:translateY(-{sweep_px}px)}}100%{{transform:translateY(0)}}}}'
        f'.d{{animation:f {sweep_dur_s:.1f}s steps({sweep_steps},end) 1}}'
        '@media (prefers-reduced-motion:reduce){.d{animation:none}}'
        '</style></defs>'
        f'<rect x="{win_x}" y="{win_y}" width="{win_w}" height="{win_h}" rx="{radius}" fill="#1A1B1E"/>'
        f'<path d="{hdr_path}" fill="url(#hg)"/>'
        f'<path d="M{win_x} {win_y + header_h}h{win_w}" stroke="#121315" stroke-width="1"/>'
        f'<circle cx="{grid_x0 + 6}" cy="{win_y + header_h // 2}" r="4.5" fill="#4A7FB5"/>'
        f'<text x="{grid_x0 + 20}" y="{win_y + header_h // 2 + 4.5}" class="t">CONTRIBUTION MATRIX</text>'
        f'<text x="{grid_x0 + grid_w}" y="{win_y + header_h // 2 + 4.5}" text-anchor="end" class="s">'
        f'<tspan class="n">{total_contribs}</tspan> contributions · <tspan class="n">{active_days}</tspan> active days · past 364d</text>'
        f'{month_texts}'
        f'<rect x="{grid_x0}" y="{grid_y0}" width="{grid_w}" height="{grid_h}" class="l0"/>'
        f'{active_tile_els}'
        f'<g clip-path="url(#gc)">{"".join(rain_rects)}</g>'
        f'{inner_box_els}'
        f'<path d="{mesh_d}" fill="none" stroke="#242A33" stroke-width="1" shape-rendering="crispEdges"/>'
        f'<text x="{grid_x0}" y="{footer_y}" class="m">26 × 14 GRID · 1 CELL = 1 DAY · UPDATED DAILY</text>'
        f'<text x="{legend_x}" y="{footer_y}" class="m">Less</text>'
        f'{legend_swatches}'
        f'<text x="{legend_x + 108}" y="{footer_y}" class="m">More</text>'
        f'<rect x="{win_x + 0.5}" y="{win_y + 0.5}" width="{win_w - 1}" height="{win_h - 1}" rx="{radius}" fill="none" stroke="rgba(255,255,255,0.14)" stroke-width="1"/>'
        '</svg>\n'
    )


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
