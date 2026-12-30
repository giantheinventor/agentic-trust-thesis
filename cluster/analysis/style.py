"""The look the thesis's figures share (figures.py; ticket main-runs/05), so that Figures 5.1, 5.2 and
F.1 to F.3 read as one set.

- **Size and type:** every figure is WIDTH wide, so that each, scaled to the thesis's text width, prints its text at
  the same size; Helvetica at 12 px, variant names and panel titles semibold. No title in the figure: the thesis's
  caption carries it, and report.md shows each figure under its label.
- **Text** wears the two text inks (plot.py's TEXT and TEXT_2), never a series colour; a colour beside it, a swatch or
  a marker, says which series it is. Inside a fill, a label is white or near-black, whichever contrasts more with it,
  so that it reads in print: near-black on all but the green and the violet.
- **Colours:** eight categorical colours in a fixed order (the first is plot.py's SERIES, the first four were the token
  kinds' already), ordered so that neighbours stay apart for colour-blind readers, and the first three on any pair; a
  ninth category is the grey OTHER. A series keeps its colour and marker in every figure: the first correct return a
  circle in the first colour, the wrong last return a square in the second, a third series a diamond in the third.
- **Dots:** circle, square and diamond of about the same area, with a 2 px ring in the surface colour; a 95 % interval
  is a 2 px line in TEXT_2 behind its dot; the line at no difference is dashed.
- **Axes:** hairline gridlines at round values, their labels in TEXT_2 below the plot, the axis' caption under them.
- **Legends** sit at the top: each key (a swatch for a fill, the marker for a dot) with its label, in rows as wide as
  the figure.
"""

import math
from collections.abc import Callable
from dataclasses import dataclass
from html import escape

from analysis.plot import GRID, SURFACE, TEXT, TEXT_2, ticks

WIDTH, MARGIN = 720, 16
FONT = "Helvetica, Arial, sans-serif"
SLOTS = ("#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647")
OTHER = "#b3b3b3"
CIRCLE, SQUARE, DIAMOND = "circle", "square", "diamond"
NEAR_BLACK = "#0b0b0b"


def start(height: float) -> list[str]:
    """A figure's first lines: its size, its type and its surface."""
    return [(f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{height:.0f}" '
             f'viewBox="0 0 {WIDTH} {height:.0f}" font-family="{FONT}" font-size="12">'),
            f'<rect width="{WIDTH}" height="{height:.0f}" fill="{SURFACE}"/>']  # fmt: skip


def end(lines: list[str]) -> str:
    return "\n".join([*lines, "</svg>"]) + "\n"


def text_width(text: str) -> float:
    """About how wide a text is at 12 px: Helvetica's characters average under 6.7 px."""
    return 6.7 * len(text)


def luminance(colour: str) -> float:
    """A colour's relative luminance (WCAG 2)."""
    channels = [int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    light, dark = sorted((luminance(a), luminance(b)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def label_ink(fill: str) -> str:
    """The colour of a label inside a fill: white or near-black, whichever contrasts more with it."""
    return SURFACE if contrast(fill, SURFACE) >= contrast(fill, NEAR_BLACK) else NEAR_BLACK


def marker(shape: str, x: float, y: float, colour: str) -> str:
    ring = f'fill="{colour}" stroke="{SURFACE}" stroke-width="2"'
    if shape == SQUARE:
        return f'<rect x="{x - 4:.1f}" y="{y - 4:.1f}" width="8" height="8" {ring}/>'
    if shape == DIAMOND:
        d = 5.6
        corners = f"{x:.1f},{y - d:.1f} {x + d:.1f},{y:.1f} {x:.1f},{y + d:.1f} {x - d:.1f},{y:.1f}"
        return f'<polygon points="{corners}" {ring}/>'
    return f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4.5" {ring}/>'


def interval(low_x: float, high_x: float, y: float) -> str:
    return f'<line x1="{low_x:.1f}" x2="{high_x:.1f}" y1="{y:.1f}" y2="{y:.1f}" stroke="{TEXT_2}" stroke-width="2"/>'


def reference(x: float, top: float, bottom: float) -> str:
    """The line at no difference."""
    return (f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{top:.1f}" y2="{bottom:.1f}" stroke="{TEXT_2}" stroke-width="1.5" '
            f'stroke-dasharray="6 4"/>')  # fmt: skip


def number(value: float) -> str:
    """A tick's label. Not plot.number, which writes values below 0.01 with an exponent: an axis can have 0 and
    negative ticks."""
    return f"{value:g}"


def round_step(span: float, most: int) -> float:
    """A round step (1, 2 or 5 times a power of 10) giving at most `most` steps over the span."""
    power = 10.0 ** math.floor(math.log10(span)) if span > 0 else 1.0
    return next(s * p for p in (power / 10, power, power * 10) for s in (1, 2, 5) if span / (s * p) <= most)


@dataclass
class Scale:
    """A horizontal axis: from low to high over width px from left, linear or logarithmic."""

    low: float
    high: float
    left: float
    width: float
    log: bool = False
    most: int = 6  # a linear axis' most steps between ticks

    def x(self, value: float) -> float:
        if self.log:
            return self.left + math.log(value / self.low) / math.log(self.high / self.low) * self.width
        return self.left + (value - self.low) / (self.high - self.low) * self.width

    def marks(self) -> list[float]:
        if self.log:
            return ticks(self.low, self.high)
        step = round_step(self.high - self.low, self.most)
        return [k * step for k in range(math.ceil(self.low / step - 1e-9), math.floor(self.high / step + 1e-9) + 1)]


def x_axis(scale: Scale, top: float, bottom: float, caption: str, label: Callable[[float], str] = number,
           keep: float | None = None) -> list[str]:  # fmt: skip
    """Gridlines at round values from top to bottom, their labels below, and the axis' caption under them. A tick too
    close to one kept would print over it, so it goes; `keep`, the line at no difference, is kept first."""
    marks = scale.marks()
    spaced = [keep] if keep is not None and scale.low <= keep <= scale.high else []
    for m in marks:
        if all(abs(scale.x(m) - scale.x(k)) >= 28 for k in spaced):
            spaced.append(m)
    out = []
    for m in sorted(spaced):
        x = scale.x(m)
        out.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{top:.1f}" y2="{bottom:.1f}" stroke="{GRID}"/>')
        out.append(f'<text x="{x:.1f}" y="{bottom + 16:.1f}" text-anchor="middle" fill="{TEXT_2}">{label(m)}</text>')
    out.append(f'<text x="{scale.left + scale.width / 2:.1f}" y="{bottom + 34:.1f}" text-anchor="middle" '
               f'fill="{TEXT_2}">{escape(caption)}</text>')  # fmt: skip
    return out


AXIS_BELOW = 48  # what x_axis() draws below the plot


@dataclass
class Key:
    """A legend's entry: a swatch of colour, or a marker of the given shape."""

    label: str
    colour: str
    shape: str | None = None


def legend(keys: list[Key]) -> tuple[list[str], float]:
    """The legend in rows across the top of the figure; and where the figure goes on below it."""
    out, x, row, top = [], float(MARGIN), 0, MARGIN
    for k in keys:
        width = 14 + text_width(k.label)
        if x > MARGIN and x + width > WIDTH - MARGIN:
            x, row = float(MARGIN), row + 1
        y = top + 8 + row * 20
        out.append(marker(k.shape, x + 5, y, k.colour) if k.shape else
                   f'<rect x="{x:.1f}" y="{y - 5:.1f}" width="10" height="10" fill="{k.colour}"/>')  # fmt: skip
        out.append(f'<text x="{x + 14:.1f}" y="{y + 4:.1f}" fill="{TEXT}">{escape(k.label)}</text>')
        x += width + 20
    return out, top + (row + 1) * 20 + 8


def bracket(low: float | None, high: float | None, form: Callable[[float], str]) -> str:
    """An interval as a tooltip shows it after its estimate: " [0.69, 0.85]", or nothing if it has no ends."""
    return f" [{form(low)}, {form(high)}]" if low is not None and high is not None else ""


def variant_name(x: float, y: float, name: str, anchor: str = "end") -> str:
    return f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}" fill="{TEXT}" font-weight="600">{escape(name)}</text>'


def hairline(y: float) -> str:
    """A rule across the figure, between groups of rows."""
    return f'<line x1="{MARGIN}" x2="{WIDTH - MARGIN}" y1="{y:.1f}" y2="{y:.1f}" stroke="{GRID}"/>'
