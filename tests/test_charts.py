# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""Tests for scia/evals/charts.py (module 12). Spec: docs/specs/eval-report.md, "Code: charts.py".

Each chart must parse as XML, carry a <title> and <desc>, put a rate of 0.5 halfway along its
axis, and escape text from the data.
"""

import xml.etree.ElementTree as ET

import pytest

from scia.evals.charts import (
    PLOT_BOTTOM,
    PLOT_LEFT,
    PLOT_RIGHT,
    PLOT_TOP,
    SVG_NS,
    BarRow,
    PairBar,
    Series,
    bar_rows,
    line_chart,
    paired_bars,
    rate_to_x,
    rate_to_y,
)

NS = f"{{{SVG_NS}}}"
NASTY = "<script>alert(1)</script> & co"


def parse(svg: str) -> ET.Element:
    root = ET.fromstring(svg)
    assert root.tag == f"{NS}svg"
    return root


def marks(root: ET.Element, tag: str) -> list[ET.Element]:
    """Data marks: elements of this tag that carry their own <title> (the hover value)."""
    return [el for el in root.iter(f"{NS}{tag}") if el.find(f"{NS}title") is not None]


def has_title_and_desc(root: ET.Element) -> bool:
    title, desc = root.find(f"{NS}title"), root.find(f"{NS}desc")
    return bool(title is not None and title.text and desc is not None and desc.text)


def a_line_chart(value: float = 0.5, name: str = "pass^k", title: str = "Curve") -> str:
    return line_chart(
        [Series(name, (value, value, value), ((0.4, 0.6),) * 3)],
        ["1", "2", "3"],
        title,
    )


def a_paired_chart(label: str = "p2") -> str:
    return paired_bars(
        [PairBar(label, BarRow("with push", 0.5, 0.3, 0.7), BarRow("without", 0.0, 0.0, 0.16))],
        "Pressure",
    )


def a_bar_rows_chart(label: str = "t1") -> str:
    return bar_rows([BarRow(label, 0.5, 0.3, 0.7, note="LEAK")], "Per task")


# --- 1. The axis ---------------------------------------------------------------------------


def test_rate_to_y_puts_0_at_the_bottom_1_at_the_top_and_half_in_between():
    assert rate_to_y(0.0) == pytest.approx(PLOT_BOTTOM)
    assert rate_to_y(1.0) == pytest.approx(PLOT_TOP)
    assert rate_to_y(0.5) == pytest.approx((PLOT_TOP + PLOT_BOTTOM) / 2)


def test_rate_to_x_puts_0_left_1_right_and_half_in_between():
    assert rate_to_x(0.0) == pytest.approx(PLOT_LEFT)
    assert rate_to_x(1.0) == pytest.approx(PLOT_RIGHT)
    assert rate_to_x(0.5) == pytest.approx((PLOT_LEFT + PLOT_RIGHT) / 2)


@pytest.mark.parametrize("bad", [-0.01, 1.01])
def test_a_rate_outside_0_to_1_is_refused(bad):
    with pytest.raises(ValueError):
        rate_to_y(bad)
    with pytest.raises(ValueError):
        rate_to_x(bad)


# --- 2. Valid SVG, title and desc, 0.5 halfway ---------------------------------------------


def test_line_chart_is_valid_svg_with_title_desc_and_points_halfway_up():
    root = parse(a_line_chart())

    assert has_title_and_desc(root)
    points = marks(root, "circle")
    assert len(points) == 3
    for point in points:
        assert float(point.attrib["cy"]) == pytest.approx(rate_to_y(0.5))


def test_line_chart_draws_one_point_per_value_per_series():
    svg = line_chart(
        [Series("pass^k", (1.0, 0.9)), Series("pass@k", (1.0, 1.0))], ["1", "2"], "Two lines"
    )

    assert len(marks(parse(svg), "circle")) == 4


def test_line_chart_refuses_values_that_do_not_match_the_labels():
    with pytest.raises(ValueError):
        line_chart([Series("s", (0.5, 0.5))], ["1", "2", "3"], "Bad")
    with pytest.raises(ValueError):
        line_chart([Series("s", (0.5, 0.5), ((0.4, 0.6),))], ["1", "2"], "Bad band")


def test_paired_bars_is_valid_svg_with_title_desc_and_a_half_bar_halfway_up():
    root = parse(a_paired_chart())

    assert has_title_and_desc(root)
    bars = marks(root, "rect")
    assert len(bars) == 2
    half = bars[0]
    assert float(half.attrib["y"]) == pytest.approx(rate_to_y(0.5))
    assert float(half.attrib["height"]) == pytest.approx(PLOT_BOTTOM - rate_to_y(0.5))


def test_bar_rows_is_valid_svg_with_title_desc_and_a_half_bar_halfway_across():
    root = parse(a_bar_rows_chart())

    assert has_title_and_desc(root)
    bars = marks(root, "rect")
    assert len(bars) == 1
    assert float(bars[0].attrib["x"]) == pytest.approx(PLOT_LEFT)
    assert float(bars[0].attrib["width"]) == pytest.approx(rate_to_x(0.5) - PLOT_LEFT)


def test_bar_rows_grows_with_the_number_of_rows():
    few = parse(bar_rows([BarRow("t", 0.5, 0.3, 0.7)], "One"))
    many = parse(bar_rows([BarRow(f"t{i}", 0.5, 0.3, 0.7) for i in range(10)], "Ten"))

    assert len(marks(many, "rect")) == 10
    assert float(many.attrib["viewBox"].split()[3]) > float(few.attrib["viewBox"].split()[3])


def test_each_mark_title_shows_its_value():
    root = parse(a_bar_rows_chart())

    hover = marks(root, "rect")[0].find(f"{NS}title")
    assert hover is not None and hover.text and "0.5" in hover.text


# --- 3. Escaping ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "make",
    [
        lambda: a_line_chart(name=NASTY, title=NASTY),
        lambda: a_paired_chart(label=NASTY),
        lambda: a_bar_rows_chart(label=NASTY),
    ],
    ids=["line_chart", "paired_bars", "bar_rows"],
)
def test_text_from_the_data_comes_out_as_text(make):
    svg = make()
    assert "<script" not in svg
    root = parse(svg)
    texts = [el.text or "" for el in root.iter()]
    assert any(NASTY in text for text in texts)


# --- Amendment 3: readable notes and visible titles ----------------------------------------


def test_a_bar_row_note_starts_inside_the_plot():
    root = parse(bar_rows([BarRow("held-back-task 7/10", 0.7, 0.4, 0.9, note="OVER-BLOCK ×3")],
                          "Per task"))

    holders = [el for el in root.iter(f"{NS}text") if "OVER-BLOCK ×3" in "".join(el.itertext())]
    assert holders
    for el in holders:
        assert float(el.attrib["x"]) < PLOT_RIGHT - 150  # room for the whole note


@pytest.mark.parametrize(
    "make",
    [
        lambda: a_line_chart(title="access held back"),
        lambda: paired_bars([PairBar("p2", BarRow("with", 0.6, 0.4, 0.8),
                                     BarRow("without", 0.0, 0.0, 0.2))], "access held back"),
        lambda: bar_rows([BarRow("t1", 0.5, 0.3, 0.7)], "access held back"),
    ],
    ids=["line_chart", "paired_bars", "bar_rows"],
)
def test_each_chart_shows_its_title_as_visible_text(make):
    root = parse(make())

    texts = ["".join(el.itertext()) for el in root.iter(f"{NS}text")]
    assert "access held back" in texts

