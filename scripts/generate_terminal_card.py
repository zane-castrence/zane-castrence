#!/usr/bin/env python3
"""Generate a razor-sharp vector SVG of Zane's macOS Terminal profile card.

Preserves the exact 44x22 half-block Aire emblem, ZANE block wordmark,
profile metadata, and Aire palette swatches from the original terminal fetch
output, centered vertically inside a crisp dark macOS Terminal window chrome.
"""

from pathlib import Path

LOGO_ROWS = [
    "              ▄▄▄██████████▄▄▄              ",
    "          ▄▄█████▀▀▀▀▀▀▀▀▀▀█████▄▄          ",
    "       ▄▄███▀▀                ▀▀███▄▄       ",
    "     ▄███▀▀                      ▀▀███▄     ",
    "    ▄██▀                            ▀██▄    ",
    "   ███▀                              ▀███   ",
    "  ███                            ▀▄▄▄  ███  ",
    " ███           ▀▀▀█████▄▄ ▄▄▄▄     ██   ███ ",
    "▄██▀                ▀████████▀▀▀   ██   ▀██▄",
    "███                 ▄███████▀       █    ███",
    "███             ▄▄██████████▄            ███",
    "███         ▀▀▀▀▀█████▀▀ ████            ███",
    "███            ▄███▀▀    ████            ███",
    "▀██▄        ▄▄██▀▀       ███            ▄██▀",
    " ███      ▀▀▀▀           ██▀            ███ ",
    "  ███                   █▀             ███  ",
    "   ███▄                ▀             ▄███   ",
    "    ▀██▄                            ▄██▀    ",
    "     ▀███▄▄                      ▄▄███▀     ",
    "       ▀▀███▄▄                ▄▄███▀▀       ",
    "          ▀▀█████▄▄▄▄▄▄▄▄▄▄█████▀▀          ",
    "              ▀▀▀██████████▀▀▀              ",
]

ZANE_ROWS = [
    "▀▀▀▀█  ▄▀▀▀▄  █▄  █  █▀▀▀▀",
    "  ▄▀   █▄▄▄█  █ ▀▄█  █▄▄▄ ",
    "▄▀     █   █  █   █  █    ",
    "▀▀▀▀▀  ▀   ▀  ▀   ▀  ▀▀▀▀▀",
]


def half_block_rects(
    rows: list[str],
    x0: float,
    y0: float,
    cell_w: float,
    half_h: float,
    row_pitch: float,
    color: str = "#4A7FB5",
) -> list[str]:
    """Convert Unicode half-block rows into seamless, crisp SVG <rect> runs."""
    rects: list[str] = []
    # Slight vertical overlap (0.2px) between touching top & bottom halves of the same row
    # avoids subpixel hairlines while preserving the crisp line gap between terminal rows.
    for r, line in enumerate(rows):
        ty = y0 + r * row_pitch
        by = ty + half_h

        for half_idx, (y_pos, h_val) in enumerate(
            [(ty, half_h + 0.15), (by - 0.15, half_h + 0.15)]
        ):
            bits = [
                (ch == "█") or (ch == "▀" and half_idx == 0) or (ch == "▄" and half_idx == 1)
                for ch in line
            ]
            c = 0
            n = len(bits)
            while c < n:
                if not bits[c]:
                    c += 1
                    continue
                start = c
                while c < n and bits[c]:
                    c += 1
                rx = x0 + start * cell_w
                rw = (c - start) * cell_w
                rects.append(
                    f'<rect x="{rx:.2f}" y="{y_pos:.2f}" width="{rw:.2f}" height="{h_val:.2f}" fill="{color}"/>'
                )
    return rects


def build_svg() -> str:
    # Canvas & window geometry
    view_w, view_h = 920, 620
    win_x, win_y = 30, 24
    win_w, win_h = 860, 566
    title_h = 46
    radius = 14

    # Terminal block grid dimensions (matches 80x24 macOS Terminal proportions)
    cell_w = 10.25
    half_h = 8.45
    row_pitch = 20.75

    # Logo spans 22 rows -> total visual height = 21 * 20.75 + 16.9 = 452.65px
    # Body area height = 520px -> equal ~33.7px top and bottom padding
    body_top = win_y + title_h
    logo_h = 21 * row_pitch + half_h * 2
    logo_y0 = body_top + (win_h - title_h - logo_h) / 2.0
    logo_x0 = win_x + 30.0

    # Right column starts 3 character columns after the 44-col logo
    right_x0 = logo_x0 + 47 * cell_w
    zane_y0 = logo_y0 + 5 * row_pitch

    logo_rects = "\n    ".join(
        half_block_rects(LOGO_ROWS, logo_x0, logo_y0, cell_w, half_h, row_pitch)
    )
    zane_rects = "\n    ".join(
        half_block_rects(ZANE_ROWS, right_x0, zane_y0, cell_w, half_h, row_pitch)
    )

    # Text rows aligned to the exact terminal row grid
    handle_y = logo_y0 + 10 * row_pitch + 13.5
    divider_y = logo_y0 + 11 * row_pitch + 7.5
    role_y = logo_y0 + 12 * row_pitch + 13.5
    stack_y = logo_y0 + 13 * row_pitch + 13.5
    github_y = logo_y0 + 14 * row_pitch + 13.5
    swatch_y = logo_y0 + 16 * row_pitch + 1.0

    val_x = right_x0 + 8 * cell_w

    # Swatches: 2 character cells wide each, 1 cell gap
    sw_w = cell_w * 2
    sw_h = half_h * 2

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {view_w} {view_h}" width="{view_w}" height="{view_h}" role="img" aria-label="Zane Castrence terminal card">
  <defs>
    <filter id="win-shadow" x="-8%" y="-8%" width="116%" height="122%">
      <feDropShadow dx="0" dy="14" stdDeviation="16" flood-color="#000000" flood-opacity="0.45"/>
    </filter>
    <clipPath id="win-clip">
      <rect x="{win_x}" y="{win_y}" width="{win_w}" height="{win_h}" rx="{radius}" ry="{radius}"/>
    </clipPath>
    <linearGradient id="titlebar-grad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#333538"/>
      <stop offset="100%" stop-color="#2B2D2F"/>
    </linearGradient>
    <style>
      .title-text {{
        font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", "Segoe UI", system-ui, sans-serif;
        font-size: 16.5px;
        font-weight: 600;
        fill: #B4B8BC;
        letter-spacing: -0.1px;
      }}
      .term-bold {{
        font-family: "SF Mono", ui-monospace, Menlo, Monaco, Consolas, "Liberation Mono", monospace;
        font-size: 16.5px;
        font-weight: 700;
        fill: #F3F4F6;
      }}
      .term-key {{
        font-family: "SF Mono", ui-monospace, Menlo, Monaco, Consolas, "Liberation Mono", monospace;
        font-size: 16.5px;
        font-weight: 700;
        fill: #4A7FB5;
      }}
      .term-val {{
        font-family: "SF Mono", ui-monospace, Menlo, Monaco, Consolas, "Liberation Mono", monospace;
        font-size: 16.5px;
        font-weight: 400;
        fill: #ECEAE4;
      }}
    </style>
  </defs>

  <!-- Window outer shadow -->
  <rect x="{win_x}" y="{win_y}" width="{win_w}" height="{win_h}" rx="{radius}" ry="{radius}" fill="#1E1E1E" filter="url(#win-shadow)"/>

  <!-- Clipped window interior -->
  <g clip-path="url(#win-clip)">
    <!-- Terminal body -->
    <rect x="{win_x}" y="{win_y}" width="{win_w}" height="{win_h}" fill="#1E1E1E"/>

    <!-- Titlebar -->
    <rect x="{win_x}" y="{win_y}" width="{win_w}" height="{title_h}" fill="url(#titlebar-grad)"/>
    <line x1="{win_x}" y1="{win_y + title_h}" x2="{win_x + win_w}" y2="{win_y + title_h}" stroke="#121314" stroke-width="1"/>

    <!-- macOS Traffic Lights -->
    <circle cx="{win_x + 26}" cy="{win_y + 23}" r="8.5" fill="#FF5F56" stroke="#E0443E" stroke-width="0.8"/>
    <circle cx="{win_x + 56}" cy="{win_y + 23}" r="8.5" fill="#FFBD2E" stroke="#DEA123" stroke-width="0.8"/>
    <circle cx="{win_x + 86}" cy="{win_y + 23}" r="8.5" fill="#27C93F" stroke="#1AAB29" stroke-width="0.8"/>

    <!-- Folder icon + window title -->
    <g transform="translate({win_x + 114}, {win_y + 15})">
      <path d="M1.5 2.5 C1.5 1.7 2.2 1 3 1 L7.2 1 L9 2.8 L17.5 2.8 C18.3 2.8 19 3.5 19 4.3 L19 14 C19 14.8 18.3 15.5 17.5 15.5 L3 15.5 C2.2 15.5 1.5 14.8 1.5 14 Z" fill="#6E7378"/>
      <rect x="1.5" y="4.8" width="17.5" height="10.7" rx="1.5" fill="#8C9197"/>
    </g>
    <text x="{win_x + 141}" y="{win_y + 28.5}" class="title-text">zanecastrence — -zsh — 80×24</text>

    <!-- Aire circular block-art logo -->
    <g id="aire-logo">
    {logo_rects}
    </g>

    <!-- ZANE block-art wordmark -->
    <g id="zane-wordmark">
    {zane_rects}
    </g>

    <!-- Handle & divider -->
    <text x="{right_x0:.2f}" y="{handle_y:.2f}" class="term-bold">zane_z4</text>
    <line x1="{right_x0:.2f}" y1="{divider_y:.2f}" x2="{right_x0 + 7 * cell_w:.2f}" y2="{divider_y:.2f}" stroke="#4A7FB5" stroke-width="1.6"/>

    <!-- Profile metadata -->
    <text x="{right_x0:.2f}" y="{role_y:.2f}" class="term-key">Role</text>
    <text x="{val_x:.2f}" y="{role_y:.2f}" class="term-val">UI/UX · Branding · Web</text>

    <text x="{right_x0:.2f}" y="{stack_y:.2f}" class="term-key">Stack</text>
    <text x="{val_x:.2f}" y="{stack_y:.2f}" class="term-val">React · Java · Python</text>

    <text x="{right_x0:.2f}" y="{github_y:.2f}" class="term-key">GitHub</text>
    <text x="{val_x:.2f}" y="{github_y:.2f}" class="term-val">zane-castrence</text>

    <!-- Aire brand color swatches -->
    <rect x="{right_x0:.2f}" y="{swatch_y:.2f}" width="{sw_w:.2f}" height="{sw_h:.2f}" fill="#4A7FB5"/>
    <rect x="{right_x0 + 3 * cell_w:.2f}" y="{swatch_y:.2f}" width="{sw_w:.2f}" height="{sw_h:.2f}" fill="#0B1D3A"/>
    <rect x="{right_x0 + 6 * cell_w:.2f}" y="{swatch_y:.2f}" width="{sw_w:.2f}" height="{sw_h:.2f}" fill="#E8E4DA"/>
  </g>

  <!-- Crisp 1px window border highlight -->
  <rect x="{win_x + 0.5}" y="{win_y + 0.5}" width="{win_w - 1}" height="{win_h - 1}" rx="{radius}" ry="{radius}" fill="none" stroke="rgba(255,255,255,0.14)" stroke-width="1"/>
</svg>
'''


def main() -> None:
    out_path = Path(__file__).resolve().parent.parent / "assets" / "terminal-card.svg"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    svg = build_svg()
    out_path.write_text(svg, encoding="utf-8")
    print(f"Wrote {out_path} ({len(svg):,} bytes)")


if __name__ == "__main__":
    main()
