"""Elapsed-time charts for an individual activity."""

from __future__ import annotations

import math
import tkinter as tk
from bisect import bisect_right
from collections.abc import Callable
from tkinter import font, ttk

from .activity_detail import ActivityDetail, Series
from .activity_map import ActivityMap

_HEART = "#ad3147"
_MOTION = "#185ca5"
_METRICS = {
    "running": "Pace (mm:ss/km)",
    "cycling": "Speed (km/h)",
    "swimming": "Pace (mm:ss/100m)",
}


def _clock(seconds: float) -> str:
    minutes, seconds = divmod(round(seconds), 60)
    return f"{minutes:02d}:{seconds:02d}"


def _elapsed(seconds: float) -> str:
    hours, seconds = divmod(round(seconds), 3600)
    return f"{hours}:{_clock(seconds)}" if hours else _clock(seconds)


def _reading(series: Series, elapsed: float) -> float | None:
    index = bisect_right(series, elapsed, key=lambda point: point[0]) - 1
    if index < 0 or elapsed > series[-1][0]:
        return None
    return series[index][1]


def _axis(values: list[float], intervals: int, pace: bool) -> list[float]:
    low, high = math.floor(min(values)), math.ceil(max(values))
    # Allow for flat lines and round the tick intervals.
    span = max(high - low, intervals)
    magnitude = 10 ** math.floor(math.log10(span / intervals))
    step = next(
        m * magnitude
        for m in (1, 2, 5, 10)
        if m * magnitude * intervals >= span
    )
    start = max(0, (low + high - intervals * step) // 2)
    ticks = [start + i * step for i in range(intervals + 1)]
    return ticks[::-1] if pace else ticks


class ActivityChart(ttk.Frame):
    """Plot heart rate and sport metrics against elapsed time."""

    def __init__(self, parent: ttk.Frame, close: Callable[[], None]) -> None:
        """Connect the time cursor and the caller's close action."""
        super().__init__(parent)
        self._data: ActivityDetail | None = None
        self._axis: tuple[float, float] | None = None
        self._time = 0.0
        heading = ttk.Frame(self)
        heading.pack(fill="x")
        ttk.Button(heading, text="Close details", command=close).pack(
            side="right"
        )
        map_status = ttk.Label(heading, foreground="#44546a")
        map_status.pack(side="right", padx=8)
        self._title = ttk.Label(heading, font="TkHeadingFont")
        self._title.pack(side="left", fill="x", expand=True)
        body = ttk.Frame(self)
        body.pack(fill="both", expand=True, pady=(3, 0))
        body.rowconfigure(0, weight=1)
        body.columnconfigure(0, weight=4, uniform="detail")
        body.columnconfigure(1, weight=3, uniform="detail")
        self._plot = ttk.Frame(body)
        self._plot.grid(row=0, column=0, sticky="nsew")
        self._map = ActivityMap(body, self._select, map_status)
        legend = ttk.Frame(self._plot)
        legend.pack(fill="x", pady=(2, 5))
        self._elapsed = ttk.Label(legend, foreground="#44546a")
        self._elapsed.pack(side="left")
        self._heart = ttk.Label(legend, foreground=_HEART)
        self._heart.pack(side="left", padx=16)
        self._motion = ttk.Label(legend, foreground=_MOTION)
        self._motion.pack(side="left")
        self._font = font.nametofont("TkDefaultFont", root=self)
        self._canvas = tk.Canvas(
            self._plot,
            width=1,
            height=1,
            background="#f7f9fc",
            highlightthickness=0,
            takefocus=True,
        )
        self._canvas.pack(fill="both", expand=True)
        self._canvas.bind("<Configure>", lambda _: self._draw())
        self._canvas.bind("<Button-1>", self._choose)
        self._canvas.bind("<B1-Motion>", self._choose)
        self._canvas.bind("<Left>", lambda _: self._select(self._time - 1))
        self._canvas.bind("<Right>", lambda _: self._select(self._time + 1))

    def load(self, detail: ActivityDetail) -> None:
        """Show the first available reading on the new chart."""
        self._data = detail
        self._plot.grid_configure(columnspan=1 if detail.route else 2)
        if detail.route:
            self._map.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        else:
            self._map.grid_remove()
        self._map.load(detail)
        self._time = min(
            (
                t
                for series in (detail.heart_rate, detail.motion)
                for t, v in series
                if v is not None
            ),
            default=detail.route[0].elapsed if detail.route else 0,
        )
        self._title.configure(text=detail.activity.title)
        self._draw()

    def _choose(self, event: tk.Event) -> None:
        if self._axis:
            self._canvas.focus_set()
            left, scale = self._axis
            self._select(round((event.x - left) / scale))

    def _select(self, elapsed: float) -> None:
        data = self._data
        if not data or not self._axis:
            return
        self._time = min(data.duration, max(0, elapsed))
        self._map.select_time(self._time)
        compact = self._canvas.winfo_width() < self._font.measure("0") * 65
        prefix = "" if compact else "Elapsed  "
        self._elapsed.configure(text=prefix + _elapsed(self._time))
        hr = _reading(data.heart_rate, self._time)
        heart = (
            f"{hr:g}" if hr else ("—" if data.heart_rate else "Not recorded")
        )
        self._heart.configure(
            text=f"{heart} bpm" if compact else f"Heart rate (bpm)  {heart}"
        )
        text = ""
        if data.sport:
            value = _reading(data.motion, self._time)
            display = "—" if data.motion else "Not recorded"
            if value is not None:
                display = (
                    f"{value:.2f}"
                    if data.sport == "cycling"
                    else _clock(value)
                )
            text = f"{_METRICS[data.sport]}  {display}"
            if compact:
                units = {
                    "running": "/km",
                    "cycling": "km/h",
                    "swimming": "/100m",
                }
                text = f"{display} {units[data.sport]}"
        self._motion.configure(text=text)
        canvas = self._canvas
        canvas.delete("cursor")
        left, scale = self._axis
        x = left + self._time * scale
        canvas.create_line(
            x,
            0,
            x,
            canvas.winfo_height() - self._font.metrics("linespace") - 6,
            fill="#44546a",
            dash=(3, 3),
            tags="cursor",
        )

    def _draw(self) -> None:
        canvas = self._canvas
        canvas.delete("all")
        self._axis = None
        data = self._data
        if not data:
            return
        line = self._font.metrics("linespace")
        margin = self._font.measure("00:00:00") // 2 + 8
        left = max(margin, self._font.measure("000") + 12)
        right = canvas.winfo_width() - (
            self._font.measure("000:00") + 14 if data.sport else margin
        )
        top, bottom = line // 2 + 4, canvas.winfo_height() - line - 6
        if right <= left or bottom <= top:
            return
        intervals = min(5, max(1, (bottom - top) // (line + 8)))
        duration = max(data.duration, 1)
        scale = (right - left) / duration
        self._axis = left, scale
        for i in range(intervals + 1):
            y = bottom - (bottom - top) * i / intervals
            canvas.create_line(left, y, right, y, fill="#d9e3ef")
        count = max(1, min(8, int(duration), (right - left) // (2 * margin)))
        for i in range(count + 1):
            elapsed = duration * i / count
            x = left + elapsed * scale
            canvas.create_line(x, top, x, bottom, fill="#e2e9f2")
            canvas.create_text(
                x,
                bottom + 4,
                text=_elapsed(elapsed),
                anchor="n",
                fill="#44546a",
            )

        for series, color, side in (
            (data.heart_rate, _HEART, "left"),
            (data.motion, _MOTION, "right"),
        ):
            if side == "right" and not data.sport:
                continue
            values = [v for _, v in series if v is not None]
            pace = side == "right" and data.sport != "cycling"
            if not values:
                continue
            ticks = _axis(values, intervals, pace)
            for i, tick in enumerate(ticks):
                y = bottom - (bottom - top) * i / intervals
                canvas.create_text(
                    left - 8 if side == "left" else right + 8,
                    y,
                    text=_clock(tick) if pace else f"{tick:g}",
                    anchor="e" if side == "left" else "w",
                    fill=color,
                )
            points = []
            for elapsed, value in series:
                if value is None:
                    self._line(points, color)
                    points = []
                    continue
                fraction = (value - ticks[0]) / (ticks[-1] - ticks[0])
                points.append(
                    (
                        left + elapsed * scale,
                        bottom - fraction * (bottom - top),
                    )
                )
            self._line(points, color)
        if not data.heart_rate and not data.motion:
            canvas.create_text(
                (left + right) / 2,
                (top + bottom) / 2,
                text="GPS only · Select a time",
                fill="#44546a",
            )
        self._select(self._time)

    def _line(self, points: list[tuple[float, float]], color: str) -> None:
        if len(points) > 1:
            self._canvas.create_line(
                points, fill=color, width=2, tags="series"
            )
        elif points:
            x, y = points[0]
            self._canvas.create_oval(
                x - 2,
                y - 2,
                x + 2,
                y + 2,
                fill=color,
                outline="",
                tags="series",
            )
