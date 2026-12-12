"""Summary bars for VO₂ max ratings and sleep stage percentages."""

from __future__ import annotations

import math
import tkinter as tk
from dataclasses import dataclass
from itertools import accumulate
from tkinter import font, ttk

type Percentages = tuple[float, ...]


@dataclass(frozen=True)
class _Band:
    end: float
    label: str
    color: str
    striped: bool = False


_VO2_LEVELS = (
    _Band(40.5, "Poor", "#bf364b"),
    _Band(44, "Fair", "#d47a23"),
    _Band(48.3, "Good", "#2b8a52"),
    _Band(54, "Excellent", "#2b6cb0"),
    _Band(100, "Superior", "#7746a6"),
)
SLEEP_STAGES = (
    ("Deep", "#2b6cb0", False),
    ("Light", "#2b8a52", False),
    ("REM", "#7746a6", False),
    ("Awake", "#e1e5eb", True),
)
ACTIVITY_COLORS = {
    "Running": "#2b8a52",
    "Cycling": "#7746a6",
    "Swimming": "#2b6cb0",
    "Weight training": "#d47a23",
}
_ACTIVITY_GROUPS = (
    ("Running", ACTIVITY_COLORS["Running"], False),
    ("Cycling", ACTIVITY_COLORS["Cycling"], False),
    ("Swimming", ACTIVITY_COLORS["Swimming"], False),
    ("Weight training & other", ACTIVITY_COLORS["Weight training"], False),
)


def vo2_rating(value: int | float) -> str:
    return next((band.label for band in _VO2_LEVELS if value < band.end), _VO2_LEVELS[-1].label)


class _IndicatorBar(tk.Canvas):
    def __init__(
        self, parent: ttk.Frame, bands: tuple[_Band, ...] = (), *, unit: str = "", empty: str = ""
    ) -> None:
        style = ttk.Style(parent)
        super().__init__(
            parent, width=1, highlightthickness=0, background=style.lookup("TFrame", "background")
        )
        self._font = font.nametofont("TkDefaultFont", root=parent)
        self._text_color = style.lookup("TLabel", "foreground") or "#19253a"
        self._bands = bands
        self._unit = unit
        self._empty = empty
        self._marker: int | float | None = None
        self.configure(height=33 + 2 * self._font.metrics("linespace"))
        self.bind("<Configure>", lambda _: self._draw())

    def _swatch(
        self,
        left: float,
        top: float,
        right: float,
        bottom: float,
        band: _Band,
        tags: tuple[str, ...],
    ) -> None:
        self.create_rectangle(left, top, right, bottom, fill=band.color, outline="", tags=tags)
        if band.striped:
            height = bottom - top
            for origin in range(math.floor(left - height), math.ceil(right), 6):
                x0 = max(left, origin)
                x1 = min(right, origin + height)
                if x0 < x1:
                    self.create_line(
                        x0,
                        bottom - (x0 - origin),
                        x1,
                        bottom - (x1 - origin),
                        fill="#929cab",
                        tags=("stripe", *tags[1:]),
                    )

    def _draw(self) -> None:
        self.delete("all")
        left = self._font.measure(f"0{self._unit}") // 2 + 5
        right_margin = self._font.measure(f"100{self._unit}") // 2 + 2
        right = min(self.winfo_width() - right_margin, round(self.winfo_fpixels("320p")))
        if right <= left:
            return
        scale = (right - left) / 100
        top, bottom = 8, 24
        if not self._bands:
            self.create_rectangle(left, top, right, bottom, fill="#e1e5eb", outline="")
        start = 0.0
        for band in self._bands:
            if band.end - start > 1e-9:
                self._swatch(
                    left + start * scale,
                    top,
                    left + band.end * scale,
                    bottom,
                    band,
                    ("band", band.label),
                )
            start = band.end

        for value in (0, 25, 50, 75, 100):
            self.create_text(
                left + value * scale,
                bottom + 5,
                text=f"{value}{self._unit}",
                anchor="n",
                fill=self._text_color,
                tags="tick",
            )
        if self._marker is not None:
            x = left + min(max(self._marker, 0), 100) * scale
            self.create_line(x, top - 4, x, bottom + 3, width=5, fill="white")
            self.create_line(x, top - 4, x, bottom + 3, width=2, fill="#19253a", tags="marker")

        line_height = self._font.metrics("linespace")
        legend_y = bottom + line_height + 12
        if not self._bands:
            self.create_text(left, legend_y, text=self._empty, anchor="w", fill=self._text_color)
        x = left
        for band in self._bands:
            entry_width = self._font.measure(band.label) + 13
            if x > left and x + entry_width > self.winfo_width() - 3:
                x = left
                legend_y += line_height + 4
            self._swatch(x, legend_y - 4, x + 8, legend_y + 4, band, ("legend_swatch", band.label))
            self.create_text(
                x + 13, legend_y, text=band.label, anchor="w", fill=self._text_color, tags="legend"
            )
            x += entry_width + 10
        height = legend_y + line_height // 2 + 5
        if int(self.cget("height")) != height:
            self.configure(height=height)


class Vo2Indicator(_IndicatorBar):
    def __init__(self, parent: ttk.Frame) -> None:
        super().__init__(parent, _VO2_LEVELS)

    def load(self, value: int | float | None) -> None:
        self._marker = value
        self._draw()


class _PercentageBar(_IndicatorBar):
    def __init__(
        self, parent: ttk.Frame, groups: tuple[tuple[str, str, bool], ...], *, empty: str
    ) -> None:
        super().__init__(parent, unit="%", empty=empty)
        self._groups = groups

    def load(self, percentages: Percentages | None) -> None:
        self._bands = ()
        if percentages is not None:
            ends = list(accumulate(percentages))
            ends[-1] = 100.0
            self._bands = tuple(
                _Band(end, f"{name} {value:.1f}%", color, striped)
                for end, value, (name, color, striped) in zip(
                    ends, percentages, self._groups, strict=True
                )
            )
        self._draw()


class SleepIndicator(_PercentageBar):
    def __init__(self, parent: ttk.Frame) -> None:
        super().__init__(parent, SLEEP_STAGES, empty="Sleep stage percentages unavailable")


class ActivityDurationIndicator(_PercentageBar):
    def __init__(self, parent: ttk.Frame) -> None:
        super().__init__(
            parent, _ACTIVITY_GROUPS, empty="Activity duration percentages unavailable"
        )

    def load(self, percentages: Percentages | None, *, has_duration: bool = True) -> None:
        self._empty = (
            "No timed activities this week"
            if has_duration is False
            else "Activity duration percentages unavailable"
        )
        super().load(percentages)
