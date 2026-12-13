"""Annual VO₂ max trend in the dashboard summary."""

from __future__ import annotations

import math
import tkinter as tk
from dataclasses import dataclass
from datetime import date
from itertools import pairwise
from tkinter import font, ttk

from .summary_indicators import VO2_LEVELS

_INK = "#153555"
_LABEL = "#44546a"


@dataclass(frozen=True)
class Vo2History:
    """Latest available VO₂ max reading for each week of a year."""

    year: int
    readings: dict[int, float]


class Vo2Chart(ttk.Frame):
    """Plot weekly VO₂ max readings over the rating bands."""

    def __init__(self, parent: ttk.Frame) -> None:
        """Set up year selection and the weekly readout."""
        super().__init__(parent)
        self.loaded_year = date.today().year
        self._history: Vo2History | None = None
        self._selected = 0
        self._axis: tuple[float, float] | None = None
        heading = ttk.Frame(self)
        heading.pack(fill="x", pady=(0, 4))
        heading.columnconfigure(1, weight=1)
        title = ttk.Label(heading, text="VO₂ max", font="TkHeadingFont")
        title.grid(row=0, column=0, sticky="w")
        year_label = ttk.Label(heading, text="Year")
        year_label.grid(row=0, column=2, padx=4)
        self.year = ttk.Combobox(
            heading,
            values=tuple(range(self.loaded_year, 1999, -1)),
            state="readonly",
            width=5,
        )
        self.year.current(0)
        self.year.grid(row=0, column=3)
        self._detail = ttk.Label(heading, foreground=_LABEL)
        self._detail.grid(row=0, column=1, sticky="w", padx=6)
        self._heading_width = (
            title.winfo_reqwidth()
            + year_label.winfo_reqwidth()
            + self.year.winfo_reqwidth()
            + 20
        )

        self._font = font.nametofont("TkDefaultFont", root=self)
        self.canvas = tk.Canvas(
            self,
            width="416p",
            height=13 * self._font.metrics("linespace"),
            background="#f7f9fc",
            highlightthickness=0,
            takefocus=True,
        )
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda _: self._draw())
        self.canvas.bind("<Button-1>", self._choose_week)
        self.canvas.bind("<Left>", lambda _: self._select(self._selected - 1))
        self.canvas.bind("<Right>", lambda _: self._select(self._selected + 1))

    def load(self, history: Vo2History) -> None:
        """Show the selected year and its latest recorded week."""
        self._history = history
        self.loaded_year = history.year
        self.year.set(str(history.year))
        self._select(max(history.readings, default=0))

    def _choose_week(self, event: tk.Event) -> None:
        if self._axis is not None:
            left, spacing = self._axis
            self.canvas.focus_set()
            self._select(round((event.x - left) / spacing))

    def _select(self, week: int) -> None:
        self._selected = min(52, max(0, week))
        text = ""
        if self._history and self._history.readings:
            value = self._history.readings.get(self._selected)
            text = (
                f"Week {self._selected} · "
                f"{value if value is not None else '—'}"
            )
        self._detail.configure(text=text)
        self._draw()

    def _draw(self) -> None:
        canvas = self.canvas
        canvas.delete("all")
        self._axis = None
        width, height = canvas.winfo_width(), canvas.winfo_height()
        if width < self._heading_width + self._detail.winfo_reqwidth():
            self._detail.grid(row=1, column=0, columnspan=4, padx=0)
        else:
            self._detail.grid(row=0, column=1, columnspan=1, padx=6)
        line = self._font.metrics("linespace")
        left = self._font.measure("100") + 12
        right = (
            width - max(self._font.measure(b.label) for b in VO2_LEVELS) - 18
        )
        top, bottom = line // 2 + 5, height - line - 8
        if right <= left or bottom <= top:
            return
        readings = self._history.readings if self._history else {}
        low = max(
            0, min(35, math.floor(min(readings.values(), default=40) - 2))
        )
        high = max(60, math.ceil(max(readings.values(), default=54) + 2))
        scale = (bottom - top) / (high - low)
        spacing = (right - left) / 52

        def y_at(value: float) -> float:
            return bottom - (value - low) * scale

        lower = bottom
        for band in VO2_LEVELS:
            upper = top if band is VO2_LEVELS[-1] else y_at(band.end)
            # Add 80% white so the line stands out against the band.
            rgb = canvas.winfo_rgb(band.color)
            tint = "#" + "".join(
                f"{round(255 * (0.8 + 0.2 * c / 65535)):02x}" for c in rgb
            )
            canvas.create_rectangle(
                left, upper, right, lower, fill=tint, outline="", tags="band"
            )
            if lower - upper >= line:
                canvas.create_text(
                    right + 8,
                    (upper + lower) / 2,
                    text=band.label,
                    anchor="w",
                    fill=_LABEL,
                )
            lower = upper

        step = next(
            s
            for s in (1, 2, 4, 13, 26, 52)
            if s * spacing >= self._font.measure("52") + 6 or s == 52
        )
        for week in range(0, 53, step):
            x = left + week * spacing
            canvas.create_line(x, top, x, bottom, fill="#ffffff", tags="grid")
            canvas.create_text(
                x, bottom + 4, text=week, anchor="n", fill=_LABEL, tags="week"
            )
        canvas.create_text(
            width - 10, bottom + 4, text="Week", anchor="ne", fill=_LABEL
        )
        tick_step = max(1, math.ceil((line + 4) / scale / 5)) * 5
        for value in range(
            math.ceil(low / tick_step) * tick_step, high + 1, tick_step
        ):
            y = y_at(value)
            canvas.create_line(
                left, y, right, y, fill="#bccada", dash=(3, 4), tags="grid"
            )
            canvas.create_text(
                left - 8, y, text=value, anchor="e", fill=_LABEL, tags="level"
            )
        canvas.create_line(
            left, top, left, bottom, right, bottom, fill="#8396ab"
        )
        if not readings:
            text = (
                "No data loaded"
                if not self._history
                else f"No VO₂ max readings in {self.loaded_year}"
            )
            canvas.create_text(
                (left + right) / 2,
                (top + bottom) / 2,
                text=text,
                width=right - left,
                justify="center",
                fill=_INK,
            )
            return

        self._axis = left, spacing
        cursor = left + self._selected * spacing
        canvas.create_line(cursor, top, cursor, bottom, fill=_INK, dash=(3, 3))
        points = [
            (week, left + week * spacing, y_at(v))
            for week, v in sorted(readings.items())
        ]
        for (week, x, y), (next_week, x2, y2) in pairwise(points):
            dash = () if next_week == week + 1 else (4, 4)
            canvas.create_line(
                x, y, x2, y2, fill=_INK, width=2, dash=dash, tags="trend"
            )
        for week, x, y in points:
            r = 4 if week == self._selected else 2
            canvas.create_oval(
                x - r,
                y - r,
                x + r,
                y + r,
                fill=_INK,
                outline="white",
                tags="point",
            )
