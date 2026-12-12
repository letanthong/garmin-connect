"""Plot daily sleep windows and resting heart rate."""

from __future__ import annotations

import math
import tkinter as tk
from calendar import monthrange
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from tkinter import font, ttk

from .summary_indicators import SLEEP_STAGES

_HOUR = 3600
_DAY = 24 * _HOUR
_RESTING_HR_COLOR = "#a83848"


@dataclass(frozen=True)
class SleepNight:
    start: datetime | None
    end: datetime | None
    total_seconds: int | float | None
    stage_seconds: tuple[int | float | None, ...]

    @property
    def clock_window(self) -> tuple[float, float] | None:
        if self.start is None or self.end is None:
            return None
        length = (self.end - self.start).total_seconds()
        if not 0 < length <= _DAY:
            return None
        midnight = datetime.combine(self.end.date(), time.min)
        return (self.start - midnight).total_seconds(), (self.end - midnight).total_seconds()

    def stage_intervals(self, start: float, end: float) -> tuple[tuple[float, float], ...]:
        window = end - start
        durations = [seconds or 0 for seconds in self.stage_seconds]
        # A local-clock window can be shorter than elapsed time across a clock change.
        scale = window / max(window, sum(durations))
        intervals = []
        for duration in durations:
            next_time = start + duration * scale
            intervals.append((start, next_time))
            start = next_time
        return tuple(intervals)


def _clock_time(seconds: float) -> str:
    hours, minutes = divmod(int(seconds % _DAY) // 60, 60)
    return f"{hours:02d}:{minutes:02d}"


def _duration(seconds: int | float | None) -> str:
    if seconds is None:
        return "--"
    hours, minutes = divmod(int(seconds) // 60, 60)
    return f"{hours:02d}:{minutes:02d}"


class MonthlySleepChart(ttk.Frame):
    def __init__(self, parent: ttk.Frame) -> None:
        super().__init__(parent)
        heading = ttk.Frame(self)
        heading.pack(fill="x", pady=(0, 4))
        self._title = ttk.Label(heading, text="Monthly sleep", font="TkHeadingFont")
        self._title.pack(side="left", padx=(0, 12))
        for name, color, striped in SLEEP_STAGES:
            swatch = tk.Canvas(heading, width=9, height=9, background=color, highlightthickness=0)
            if striped:
                swatch.create_rectangle(0, 0, 9, 9, fill="#929cab", stipple="gray25", outline="")
            swatch.pack(side="left", padx=(0, 4))
            ttk.Label(heading, text=name).pack(side="left", padx=(0, 9))
        legend_line = tk.Canvas(
            heading,
            width=16,
            height=9,
            background=ttk.Style(heading).lookup("TFrame", "background"),
            highlightthickness=0,
        )
        legend_line.create_line(0, 4, 16, 4, fill=_RESTING_HR_COLOR, width=2)
        legend_line.create_oval(5, 1, 11, 7, fill=_RESTING_HR_COLOR, outline="")
        legend_line.pack(side="left", padx=(0, 4))
        ttk.Label(heading, text="Resting HR").pack(side="left", padx=(0, 9))
        ttk.Label(heading, text="Stage order illustrative").pack(side="left")

        self._canvas = tk.Canvas(
            self, width=1, height=1, background="#f7f9fc", highlightthickness=0, takefocus=True
        )
        self._canvas.pack(fill="both", expand=True)
        self._canvas.bind("<Configure>", lambda _: self._draw())
        self._canvas.bind("<Button-1>", self._choose_night)
        self._canvas.bind("<Left>", lambda _: self._select_day(self._selected - 1))
        self._canvas.bind("<Right>", lambda _: self._select_day(self._selected + 1))
        self._details = ttk.Label(self)
        self._details.pack(anchor="w", pady=(3, 0))
        self._font = font.nametofont("TkDefaultFont", root=self)
        self._left = self._font.measure("00:00") + 16
        self._right_margin = self._font.measure("000 bpm") + 16
        self._dates: tuple[date, ...] = ()
        self._nights: dict[date, SleepNight] = {}
        self._resting_heart_rates: dict[date, int | float] = {}
        self._selected = 0

    def load(
        self,
        period: tuple[date, date],
        nights: dict[date, SleepNight],
        resting_heart_rates: dict[date, int | float],
    ) -> None:
        start, end = period
        dates = tuple(start + timedelta(days=offset) for offset in range((end - start).days + 1))
        latest = max(max(nights, default=start), max(resting_heart_rates, default=start))
        selected = self._selected if dates == self._dates else (latest - start).days
        self._dates = dates
        self._nights = nights
        self._resting_heart_rates = resting_heart_rates
        month_end = start.replace(day=monthrange(start.year, start.month)[1])
        if start.day == 1 and end == month_end:
            title = f"Sleep in {start:%B %Y}"
        elif start == end:
            title = f"Sleep on {start}"
        else:
            title = f"Sleep from {start} to {end}"
        self._title.configure(text=title)
        self._select_day(selected)

    def _select_day(self, day: int) -> None:
        if not self._dates:
            return
        self._selected = min(max(0, day), len(self._dates) - 1)
        selected_date = self._dates[self._selected]
        night = self._nights.get(selected_date)
        if night is None:
            text = f"{selected_date} | No sleep record"
        else:
            window = night.clock_window
            times = (
                f"{_clock_time(window[0])} to {_clock_time(window[1])}"
                if window
                else "No clock times"
            )
            durations = " · ".join(
                f"{stage[0]} {_duration(seconds)}"
                for stage, seconds in zip(SLEEP_STAGES, night.stage_seconds, strict=True)
            )
            text = (
                f"{selected_date} | {times} · Asleep {_duration(night.total_seconds)} · {durations}"
            )
        if (reading := self._resting_heart_rates.get(selected_date)) is not None:
            text = f"{text} · Resting HR {reading:g} bpm"
        self._details.configure(text=text)
        self._draw()

    def _choose_night(self, event: tk.Event) -> None:
        right = self._canvas.winfo_width() - self._right_margin
        if self._dates and self._left <= event.x < right:
            spacing = (right - self._left) / len(self._dates)
            self._canvas.focus_set()
            self._select_day(int((event.x - self._left) / spacing))

    def _draw_heart_rate(
        self, left: int, right: int, top: int, bottom: int, spacing: float, tick_capacity: int
    ) -> None:
        if not self._resting_heart_rates:
            return
        values = self._resting_heart_rates.values()
        low = max(0, math.floor((min(values) - 1) / 5) * 5)
        high = math.ceil((max(values) + 1) / 5) * 5
        step = 5 * max(1, math.ceil((high - low) / (5 * min(4, tick_capacity))))
        high = low + math.ceil((high - low) / step) * step

        def y_at(bpm: int | float) -> float:
            return bottom - (bpm - low) * (bottom - top) / (high - low)

        canvas = self._canvas
        canvas.create_line(right, top, right, bottom, fill="#d9e3ef", tags="rhr_axis")
        for tick in range(low, high + step, step):
            y = y_at(tick)
            canvas.create_line(right, y, right + 4, y, fill=_RESTING_HR_COLOR)
            canvas.create_text(
                right + 7,
                y,
                text=f"{tick} bpm",
                anchor="w",
                fill=_RESTING_HR_COLOR,
                tags="rhr_tick",
            )

        previous = None
        for index, day in enumerate(self._dates):
            reading = self._resting_heart_rates.get(day)
            if reading is None:
                previous = None
                continue
            x, y = left + (index + 0.5) * spacing, y_at(reading)
            if previous is not None:
                canvas.create_line(
                    *previous, x, y, fill=_RESTING_HR_COLOR, width=2, tags="rhr_line"
                )
            canvas.create_oval(
                x - 3,
                y - 3,
                x + 3,
                y + 3,
                fill=_RESTING_HR_COLOR,
                outline="#ffffff",
                tags="rhr_point",
            )
            previous = (x, y)

    def _draw(self) -> None:
        canvas = self._canvas
        canvas.delete("all")
        width, height = canvas.winfo_width(), canvas.winfo_height()
        if width <= 1 or height <= 1:
            return
        if not self._dates:
            canvas.create_text(width / 2, height / 2, text="No data loaded", fill="#44546a")
            return

        left, right = self._left, width - self._right_margin
        spacing = (right - left) / len(self._dates)
        line_height = self._font.metrics("linespace")
        show_totals = spacing >= self._font.measure("00:00") + 3 and height > 5 * line_height
        top, bottom = line_height // 2 + 2, height - line_height - 4
        if show_totals:
            bottom -= line_height
        if right <= left or bottom <= top:
            return

        windows = {
            day: window
            for day, night in self._nights.items()
            if (window := night.clock_window) is not None
        }
        first = min((window[0] for window in windows.values()), default=-4 * _HOUR)
        last = max((window[1] for window in windows.values()), default=8 * _HOUR)
        tick_capacity = max(2, (bottom - top) // (line_height + 3))
        step = next(
            hours * _HOUR
            for hours in (1, 2, 3, 4, 6, 8, 12, 24)
            if math.ceil(last / (hours * _HOUR)) - math.floor(first / (hours * _HOUR))
            <= tick_capacity
        )
        start = math.floor(first / step) * step
        end = math.ceil(last / step) * step

        def y_at(seconds: float) -> float:
            return top + (seconds - start) * (bottom - top) / (end - start)

        selection_x = left + self._selected * spacing
        canvas.create_rectangle(
            selection_x, top, selection_x + spacing, height, fill="#e8f1fb", outline=""
        )
        for tick in range(start, end + step, step):
            y = y_at(tick)
            canvas.create_line(left, y, right, y, fill="#b9c9dc" if tick == 0 else "#d9e3ef")
            canvas.create_text(
                left - 7, y, text=_clock_time(tick), anchor="e", fill="#44546a", tags="clock_tick"
            )

        crosses_month = self._dates[0].month != self._dates[-1].month
        widest_label = "12-31" if crosses_month else "31"
        day_step = max(1, math.ceil((self._font.measure(widest_label) + 3) / spacing))
        for index, day in enumerate(self._dates):
            x = left + (index + 0.5) * spacing
            if index % day_step == 0:
                label = f"{day:%m-%d}" if crosses_month else str(day.day)
                canvas.create_text(
                    x, bottom + 2, text=label, anchor="n", fill="#44546a", tags="calendar_day"
                )
            night = self._nights.get(day)
            if night is None:
                continue
            if show_totals:
                canvas.create_text(
                    x,
                    bottom + line_height + 2,
                    text=_duration(night.total_seconds),
                    anchor="n",
                    fill="#44546a",
                    tags="sleep_total",
                )
            if day not in windows:
                continue

            bed, wake = windows[day]
            half_bar = min(spacing * 0.34, 20)
            x0, x1 = x - half_bar, x + half_bar
            canvas.create_rectangle(
                x0, y_at(bed), x1, y_at(wake), fill="#e8edf4", outline="", tags="sleep_window"
            )
            for (name, color, striped), (stage_start, stage_end) in zip(
                SLEEP_STAGES, night.stage_intervals(bed, wake), strict=True
            ):
                if stage_end <= stage_start:
                    continue
                y0, y1 = y_at(stage_start), y_at(stage_end)
                canvas.create_rectangle(
                    x0, y0, x1, y1, fill=color, outline="", tags=("stage", name)
                )
                if striped:
                    canvas.create_rectangle(
                        x0,
                        y0,
                        x1,
                        y1,
                        fill="#929cab",
                        stipple="gray25",
                        outline="",
                        tags="awake_stripes",
                    )
            canvas.create_rectangle(x0, y_at(bed), x1, y_at(wake), outline="#8293a8")

        self._draw_heart_rate(left, right, top, bottom, spacing, tick_capacity)
