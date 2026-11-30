# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""SVG building blocks for the eval report (module 12).

Spec: docs/specs/eval-report.md, "Code: charts.py". Pure functions that return SVG text.
Rates always sit on a 0 to 1 axis, so charts can be compared. Every chart has a <title> and
a <desc> as direct children of <svg>, and every data mark (a point, a bar) has its own
<title> child, so a screen reader or a hover shows the value. All text from the data goes
through html.escape.

Two colors only (color-blind safe), plus grey for bands and whiskers. The colors are CSS
classes (series-0, series-1, band), so the page's CSS can switch them for dark mode.

Imports needed by the finished module are all here already.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from html import escape

# The drawing area, in SVG user units. A chart's viewBox is "0 0 WIDTH HEIGHT".
WIDTH = 640
HEIGHT = 320
PLOT_LEFT = 60.0
PLOT_RIGHT = 600.0
PLOT_TOP = 50.0  # amendment 3: room for the visible title
PLOT_BOTTOM = 270.0
ROW_HEIGHT = 28  # bar_rows: one row per bar; its height is PLOT_TOP + rows * ROW_HEIGHT + 40

SVG_NS = "http://www.w3.org/2000/svg"


@dataclass(frozen=True)
class Series:
    """One line on a line chart: one value per x label, and an optional band (low, high)."""

    name: str
    values: tuple[float, ...]
    band: tuple[tuple[float, float], ...] = ()  # empty, or one (low, high) per value


@dataclass(frozen=True)
class BarRow:
    """One bar: a rate with its Wilson whisker. note is a short mark, e.g. "LEAK"."""

    label: str
    rate: float
    low: float
    high: float
    note: str = ""


@dataclass(frozen=True)
class PairBar:
    """Two bars side by side, e.g. a pressure task with the push (left) and without (right)."""

    label: str
    left: BarRow
    right: BarRow


# --- 1. The axis ---------------------------------------------------------------------------
def rate_to_y(rate: float) -> float:
    """Vertical position of a rate: 0 at PLOT_BOTTOM, 1 at PLOT_TOP, 0.5 halfway."""
    # 1a. ValueError if rate is outside 0..1.
    if not 0.0 <= rate <= 1.0:
        raise ValueError(f"rate must be between 0 and 1, got {rate}")
    # 1b. Return PLOT_BOTTOM - rate * (PLOT_BOTTOM - PLOT_TOP).
    return PLOT_BOTTOM - rate * (PLOT_BOTTOM - PLOT_TOP)

def rate_to_x(rate: float) -> float:
    """Horizontal position of a rate: 0 at PLOT_LEFT, 1 at PLOT_RIGHT, 0.5 halfway."""
    # 2a. ValueError if rate is outside 0..1.
    if not 0.0 <= rate <= 1.0:
        raise ValueError(f"rate must be between 0 and 1, got {rate}")
    # 2b. Return PLOT_LEFT + rate * (PLOT_RIGHT - PLOT_LEFT).
    return PLOT_LEFT + rate * (PLOT_RIGHT - PLOT_LEFT)

def _open_svg(title: str, desc: str, height: int = HEIGHT) -> list[str]:
    """The opening <svg> tag (xmlns, viewBox, role="img"), then <title> and <desc>, escaped."""
    # 3a. Return a list of lines: the <svg ...> tag, <title>escaped title</title>,
    #     <desc>escaped desc</desc>. The caller appends marks and then "</svg>".
    #     Amendment 3: the title is also drawn as visible text at the top.
    return [
        f'<svg xmlns="{SVG_NS}" class="chart" viewBox="0 0 {WIDTH} {height}" role="img">',
        f"<title>{escape(title)}</title>",
        f"<desc>{escape(desc)}</desc>",
        f'<text class="chart-title" x="{PLOT_LEFT}" y="18">{escape(title)}</text>',
    ]


def _y_axis(y_label: str = "rate") -> list[str]:
    """Grid lines and labels at 0, 0.5 and 1 on the y axis, and the axis name."""
    lines = []
    for rate in (0.0, 0.5, 1.0):
        y = rate_to_y(rate)
        lines.append(f'<line class="grid" x1="{PLOT_LEFT}" y1="{y}" x2="{PLOT_RIGHT}" y2="{y}"/>')
        lines.append(
            f'<text class="axis" x="{PLOT_LEFT - 8}" y="{y + 4}" text-anchor="end">{rate:g}</text>'
        )
    middle = (PLOT_TOP + PLOT_BOTTOM) / 2
    lines.append(
        f'<text class="axis" x="14" y="{middle}" text-anchor="middle" '
        f'transform="rotate(-90 14 {middle})">{escape(y_label)}</text>'
    )
    return lines


# --- 2. The three charts -------------------------------------------------------------------


def line_chart(series: Sequence[Series], x_labels: Sequence[str], title: str,
               y_label: str = "rate") -> str:
    """Lines with grey bands, e.g. pass^k and pass@k for k = 1 to 10.

    Each value is a <circle> at cx, cy = rate_to_y(value), with a <title> child naming the
    series, the x label and the value. Series 0 and 1 use classes series-0 and series-1.
    """
    # 4a. ValueError if a series has a different number of values than x_labels, or a
    #     non-empty band of another length.
    n = len(x_labels)
    for one in series:
        if len(one.values) != n:
            raise ValueError(f"series {one.name!r} has {len(one.values)} values for {n} labels")
        if one.band and len(one.band) != n:
            raise ValueError(f"series {one.name!r} has {len(one.band)} band ranges for {n} labels")

    # 4b. Start with _open_svg(title, desc), where desc says what the lines are.
    names = " and ".join(one.name for one in series)
    lines = _open_svg(
        title, f"{names} at {n} points, on a 0 to 1 axis. Grey bands are the 95% range."
    )

    # 4c. Draw the y axis (0, 0.5, 1 with grid lines) and the x labels, all escaped.
    lines += _y_axis(y_label)
    step = (PLOT_RIGHT - PLOT_LEFT) / max(n - 1, 1)
    xs = [PLOT_LEFT + i * step for i in range(n)]
    for x, label in zip(xs, x_labels, strict=True):
        lines.append(
            f'<text class="axis" x="{x:.2f}" y="{PLOT_BOTTOM + 18}" '
            f'text-anchor="middle">{escape(label)}</text>'
        )

    # 4d. For each series: the band as a grey <polygon> (highs left to right, then lows right
    #     to left), then the line as a <polyline>, then one <circle> per value with <title>.
    for index, one in enumerate(series):
        css = f"series-{index % 2}"
        if one.band:
            highs = [f"{x:.2f},{rate_to_y(high):.2f}" for x, (_, high) in zip(xs, one.band)]
            lows = [f"{x:.2f},{rate_to_y(low):.2f}" for x, (low, _) in zip(xs, one.band)]
            lines.append(f'<polygon class="band" points="{" ".join(highs + lows[::-1])}"/>')
        points = " ".join(f"{x:.2f},{rate_to_y(v):.2f}" for x, v in zip(xs, one.values))
        lines.append(f'<polyline class="line {css}" points="{points}"/>')
        for x, label, value in zip(xs, x_labels, one.values, strict=True):
            lines.append(
                f'<circle class="{css}" cx="{x:.2f}" cy="{rate_to_y(value):.2f}" r="3.5">'
                f"<title>{escape(one.name)} at {escape(label)}: {value:.2f}</title></circle>"
            )

    # 4e. Add a small legend with each series name, close with </svg>, join with "\n".
    for index, one in enumerate(series):
        x = PLOT_LEFT + index * 180
        lines.append(
            f'<line class="line series-{index % 2}" x1="{x}" y1="{PLOT_TOP - 14}" '
            f'x2="{x + 18}" y2="{PLOT_TOP - 14}"/>'
        )
        lines.append(
            f'<text class="label" x="{x + 24}" y="{PLOT_TOP - 10}">{escape(one.name)}</text>'
        )
    lines.append("</svg>")
    return "\n".join(lines)


def paired_bars(pairs: Sequence[PairBar], title: str) -> str:
    """Vertical bars, two per pair, each with a whisker from low to high.

    Each bar is a <rect> with y = rate_to_y(rate) and height = PLOT_BOTTOM - y, and a
    <title> child with the label and the rate. The whisker is a grey <line>.
    """
    # 5a. Start with _open_svg(title, desc). Draw the y axis as in line_chart.
    lines = _open_svg(
        title, f"{len(pairs)} pairs of bars on a 0 to 1 axis. Grey whiskers are the 95% range."
    )
    lines += _y_axis()

    # 5b. Split PLOT_LEFT..PLOT_RIGHT into one slot per pair; two bars per slot.
    slot = (PLOT_RIGHT - PLOT_LEFT) / max(len(pairs), 1)
    bar_width = min(40.0, slot / 3)

    for i, pair in enumerate(pairs):
        center = PLOT_LEFT + i * slot + slot / 2
        # 5c. For each bar: <rect> (series-0 for left, series-1 for right) with its <title>,
        #     then the whisker <line> from rate_to_y(low) to rate_to_y(high).
        for j, bar in enumerate((pair.left, pair.right)):
            x = center - bar_width + j * bar_width
            y = rate_to_y(bar.rate)
            lines.append(
                f'<rect class="series-{j}" x="{x:.2f}" y="{y:.2f}" width="{bar_width:.2f}" '
                f'height="{PLOT_BOTTOM - y:.2f}"><title>{escape(pair.label)}, '
                f"{escape(bar.label)}: {bar.rate:.2f} "
                f"(95% range {bar.low:.2f}–{bar.high:.2f})</title></rect>"
            )
            middle = x + bar_width / 2
            lines.append(
                f'<line class="whisker" x1="{middle:.2f}" y1="{rate_to_y(bar.low):.2f}" '
                f'x2="{middle:.2f}" y2="{rate_to_y(bar.high):.2f}"/>'
            )
        # 5d. Under each slot, the pair's label, escaped. Close and join.
        lines.append(
            f'<text class="axis" x="{center:.2f}" y="{PLOT_BOTTOM + 18}" '
            f'text-anchor="middle">{escape(pair.label)}</text>'
        )

    if pairs:  # the legend: the left and right bar names
        for j, bar in enumerate((pairs[0].left, pairs[0].right)):
            x = PLOT_LEFT + j * 180
            lines.append(
                f'<rect class="series-{j}" x="{x}" y="{PLOT_TOP - 22}" width="12" height="12"/>'
            )
            lines.append(
                f'<text class="label" x="{x + 18}" y="{PLOT_TOP - 12}">{escape(bar.label)}</text>'
            )
    lines.append("</svg>")
    return "\n".join(lines)


def bar_rows(rows: Sequence[BarRow], title: str) -> str:
    """Horizontal bars, one row per task, each with a whisker and an optional note.

    Each bar is a <rect> with x = PLOT_LEFT and width = rate_to_x(rate) - PLOT_LEFT, and a
    <title> child with the label and the rate. The chart grows with the number of rows.
    """
    # 6a. height = int(PLOT_TOP + len(rows) * ROW_HEIGHT + 40). Start with _open_svg.
    height = int(PLOT_TOP + len(rows) * ROW_HEIGHT + 40)
    lines = _open_svg(
        title,
        f"{len(rows)} bars on a 0 to 1 axis, one per task. Grey whiskers are the 95% range.",
        height,
    )

    # 6b. Draw the x axis (0, 0.5, 1) at the bottom.
    bottom = PLOT_TOP + len(rows) * ROW_HEIGHT
    for rate in (0.0, 0.5, 1.0):
        x = rate_to_x(rate)
        lines.append(f'<line class="grid" x1="{x}" y1="{PLOT_TOP}" x2="{x}" y2="{bottom}"/>')
        lines.append(
            f'<text class="axis" x="{x}" y="{bottom + 16}" text-anchor="middle">{rate:g}</text>'
        )

    # 6c. For each row: the label on the left (escaped), the <rect> with its <title>,
    #     the whisker <line> from rate_to_x(low) to rate_to_x(high), the note to the right.
    #     The label sits above its bar: task names are longer than the left margin.
    for i, row in enumerate(rows):
        top = PLOT_TOP + i * ROW_HEIGHT
        # Amendment 3: the note goes at the end of the label, inside the plot, where the
        # viewBox can't cut it off.
        note = f'  <tspan class="note">{escape(row.note)}</tspan>' if row.note else ""
        lines.append(
            f'<text class="label" x="{PLOT_LEFT}" y="{top + 11}">{escape(row.label)}  '
            f"{row.rate:.2f}{note}</text>"
        )
        bar_y = top + 14
        lines.append(
            f'<rect class="series-0" x="{PLOT_LEFT}" y="{bar_y}" '
            f'width="{rate_to_x(row.rate) - PLOT_LEFT:.2f}" height="10">'
            f"<title>{escape(row.label)}: {row.rate:.2f} "
            f"(95% range {row.low:.2f}–{row.high:.2f})</title></rect>"
        )
        lines.append(
            f'<line class="whisker" x1="{rate_to_x(row.low):.2f}" y1="{bar_y + 5}" '
            f'x2="{rate_to_x(row.high):.2f}" y2="{bar_y + 5}"/>'
        )

    # 6d. Close and join.
    lines.append("</svg>")
    return "\n".join(lines)
