"""Plot daily sleep windows and resting heart rate."""

from __future__ import annotations

import math
import tkinter as tk
from calendar import monthrange
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from tkinter import font, ttk

from .chart_heading import ChartHeading
from .summary_indicators import SLEEP_STAGES

_HOUR = 3600
_DAY = 24 * _HOUR
_SLEEP_BOUNDARIES = (-_HOUR, 7 * _HOUR)
_SLEEP_BOUNDARY_COLOR = "#d02632"
_PLOT_RIGHT_MARGIN = 12
_HEART_RATE_SERIES = (
    ("resting", "Resting", "#a83848"),
    ("highest", "Highest", "#245aa4"),
)


@dataclass(frozen=True)
class SleepNight:
    """Local sleep times and recorded stage durations in seconds."""

    start: datetime | None
    end: datetime | None
    total_seconds: int | float | None
    stage_seconds: tuple[int | float | None, ...]

    @property
    def clock_window(self) -> tuple[float, float] | None:
        """Return offsets in seconds from midnight on the wake date."""
        if self.start is None or self.end is None:
            return None
        length = (self.end - self.start).total_seconds()
        if not 0 < length <= _DAY:
            return None
        midnight = datetime.combine(self.end.date(), time.min)
        return (self.start - midnight).total_seconds(), (
            self.end - midnight
        ).total_seconds()

    def stage_intervals(
        self, start: float, end: float
    ) -> tuple[tuple[float, float], ...]:
        """Fit the stage durations into the given clock window."""
        window = end - start
        durations = [seconds or 0 for seconds in self.stage_seconds]
        # Clock changes can shorten the apparent sleep window.
        scale = window / max(window, sum(durations))
        intervals = []
        for duration in durations:
            next_time = start + duration * scale
            intervals.append((start, next_time))
            start = next_time
        return tuple(intervals)


@dataclass(frozen=True)
class DailyHeartRate:
    """Resting and peak heart rates for one day in bpm."""

    resting: int | float | None
    highest: int | float | None


def _clock_time(seconds: float) -> str:
    hours, minutes = divmod(int(seconds % _DAY) // 60, 60)
    return f"{hours:02d}:{minutes:02d}"


def _duration(seconds: int | float | None) -> str:
    if seconds is None:
        return "--"
    hours, minutes = divmod(int(seconds) // 60, 60)
    return f"{hours:02d}:{minutes:02d}"


def _calendar_labels(
    canvas: tk.Canvas,
    label_font: font.Font,
    dates: tuple[date, ...],
    left: int,
    spacing: float,
    bottom: int,
) -> None:
    crosses_month = dates[0].month != dates[-1].month
    widest_label = "12-31" if crosses_month else "31"
    day_step = max(
        1, math.ceil((label_font.measure(widest_label) + 3) / spacing)
    )
    for index in range(0, len(dates), day_step):
        day = dates[index]
        label = f"{day:%m-%d}" if crosses_month else str(day.day)
        canvas.create_text(
            left + (index + 0.5) * spacing,
            bottom + 2,
            text=label,
            anchor="n",
            fill="#44546a",
            tags="calendar_day",
        )


def _past_months(today: date) -> dict[str, date]:
    """List completed months newest first, back to January 2000."""
    months = {}
    start = today.replace(day=1)
    while start > date(2000, 1, 1):
        start = (start - timedelta(days=1)).replace(day=1)
        months[start.strftime("%B %Y")] = start
    return months


class MonthlySleepChart(ttk.Frame):
    """Display sleep stages within each night's local clock window."""

    def __init__(self, parent: ttk.Frame) -> None:
        """Set up the stage legend and day selection controls."""
        super().__init__(parent)
        self.heading = ChartHeading(
            self, "Sleep", "This month", "Month", _past_months(date.today())
        )
        self.heading.pack(fill="x", pady=(0, 4))
        legend = self.heading.legend
        for name, color, striped in SLEEP_STAGES:
            swatch = tk.Canvas(
                legend,
                width=9,
                height=9,
                background=color,
                highlightthickness=0,
            )
            if striped:
                swatch.create_rectangle(
                    0, 0, 9, 9, fill="#929cab", stipple="gray25", outline=""
                )
            swatch.pack(side="left", padx=(0, 4))
            ttk.Label(legend, text=name).pack(side="left", padx=(0, 9))
        ttk.Label(legend, text="Stage order illustrative").pack(side="left")

        self._canvas = tk.Canvas(
            self,
            width=1,
            height=1,
            background="#f7f9fc",
            highlightthickness=0,
            takefocus=True,
        )
        self._canvas.pack(fill="both", expand=True)
        self._canvas.bind("<Configure>", lambda _: self._draw())
        self._canvas.bind("<Button-1>", self._choose_night)
        self._canvas.bind(
            "<Left>", lambda _: self._select_day(self._selected - 1)
        )
        self._canvas.bind(
            "<Right>", lambda _: self._select_day(self._selected + 1)
        )
        self._details = ttk.Label(self)
        self._details.pack(anchor="w", pady=(3, 0))
        self._font = font.nametofont("TkDefaultFont", root=self)
        self._left = self._font.measure("00:00") + 16
        self._dates: tuple[date, ...] = ()
        self._nights: dict[date, SleepNight] = {}
        self._selected = 0

    def load(
        self,
        period: tuple[date, date],
        nights: dict[date, SleepNight],
    ) -> None:
        """Show recorded nights over the inclusive date range."""
        start, end = period
        dates = tuple(
            start + timedelta(days=offset)
            for offset in range((end - start).days + 1)
        )
        latest = max(nights, default=start)
        selected = (
            self._selected if dates == self._dates else (latest - start).days
        )
        self._dates = dates
        self._nights = nights
        month_end = start.replace(day=monthrange(start.year, start.month)[1])
        self.heading.loaded_window = self.heading.selector.get()
        if start.day == 1 and end == month_end:
            title = f"Sleep in {start:%B %Y}"
        elif start == end:
            title = f"Sleep on {start}"
        else:
            title = f"Sleep from {start} to {end}"
        self.heading.title.configure(text=title)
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
                for stage, seconds in zip(
                    SLEEP_STAGES, night.stage_seconds, strict=True
                )
            )
            text = (
                f"{selected_date} | {times} · "
                f"Asleep {_duration(night.total_seconds)} · {durations}"
            )
        self._details.configure(text=text)
        self._draw()

    def _choose_night(self, event: tk.Event) -> None:
        right = self._canvas.winfo_width() - _PLOT_RIGHT_MARGIN
        if self._dates and self._left <= event.x < right:
            spacing = (right - self._left) / len(self._dates)
            self._canvas.focus_set()
            self._select_day(int((event.x - self._left) / spacing))

    def _draw(self) -> None:
        canvas = self._canvas
        canvas.delete("all")
        width, height = canvas.winfo_width(), canvas.winfo_height()
        if width <= 1 or height <= 1:
            return
        if not self._dates:
            canvas.create_text(
                width / 2, height / 2, text="No data loaded", fill="#44546a"
            )
            return

        left, right = self._left, width - _PLOT_RIGHT_MARGIN
        spacing = (right - left) / len(self._dates)
        line_height = self._font.metrics("linespace")
        show_totals = (
            spacing >= self._font.measure("00:00") + 3
            and height > 5 * line_height
        )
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
        first = min(
            (window[0] for window in windows.values()), default=-4 * _HOUR
        )
        last = max(
            (window[1] for window in windows.values()), default=8 * _HOUR
        )
        first = min(first, _SLEEP_BOUNDARIES[0])
        last = max(last, _SLEEP_BOUNDARIES[-1])
        tick_capacity = max(2, (bottom - top) // (line_height + 3))
        step = next(
            hours * _HOUR
            for hours in (1, 2, 3, 4, 6, 8, 12, 24)
            if math.ceil(last / (hours * _HOUR))
            - math.floor(first / (hours * _HOUR))
            <= tick_capacity
        )
        start = math.floor(first / step) * step
        end = math.ceil(last / step) * step

        def y_at(seconds: float) -> float:
            return top + (seconds - start) * (bottom - top) / (end - start)

        evening_y, morning_y = (
            y_at(boundary) for boundary in _SLEEP_BOUNDARIES
        )
        evening_label_y, morning_label_y = evening_y, morning_y
        if morning_y - evening_y < line_height:
            centered = (evening_y + morning_y - line_height) / 2
            evening_label_y = max(top, min(centered, bottom - line_height))
            morning_label_y = evening_label_y + line_height

        selection_x = left + self._selected * spacing
        canvas.create_rectangle(
            selection_x,
            top,
            selection_x + spacing,
            height,
            fill="#e8f1fb",
            outline="",
        )
        for tick in range(start, end + step, step):
            y = y_at(tick)
            canvas.create_line(
                left, y, right, y, fill="#b9c9dc" if tick == 0 else "#d9e3ef"
            )
            if (
                min(abs(y - evening_label_y), abs(y - morning_label_y))
                >= line_height
            ):
                canvas.create_text(
                    left - 7,
                    y,
                    text=_clock_time(tick),
                    anchor="e",
                    fill="#44546a",
                    tags="clock_tick",
                )

        _calendar_labels(
            canvas, self._font, self._dates, left, spacing, bottom
        )
        for index, day in enumerate(self._dates):
            x = left + (index + 0.5) * spacing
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
                x0,
                y_at(bed),
                x1,
                y_at(wake),
                fill="#e8edf4",
                outline="",
                tags="sleep_window",
            )
            for (name, color, striped), (stage_start, stage_end) in zip(
                SLEEP_STAGES, night.stage_intervals(bed, wake), strict=True
            ):
                if stage_end <= stage_start:
                    continue
                y0, y1 = y_at(stage_start), y_at(stage_end)
                canvas.create_rectangle(
                    x0,
                    y0,
                    x1,
                    y1,
                    fill=color,
                    outline="",
                    tags=("stage", name),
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
            canvas.create_rectangle(
                x0, y_at(bed), x1, y_at(wake), outline="#8293a8"
            )

        for boundary, y, label_y in zip(
            _SLEEP_BOUNDARIES,
            (evening_y, morning_y),
            (evening_label_y, morning_label_y),
            strict=True,
        ):
            canvas.create_line(
                left,
                y,
                right,
                y,
                fill=_SLEEP_BOUNDARY_COLOR,
                dash=(5, 3),
                tags="sleep_boundary",
            )
            canvas.create_text(
                left - 7,
                label_y,
                text=_clock_time(boundary),
                anchor="e",
                fill=_SLEEP_BOUNDARY_COLOR,
                tags="sleep_boundary_label",
            )


class HeartRateChart(ttk.Frame):
    """Plot daily resting and peak heart rates on the same scale."""

    def __init__(self, parent: ttk.Frame) -> None:
        """Create the heart rate chart and daily readout."""
        super().__init__(parent)
        heading = ttk.Frame(self)
        heading.pack(fill="x", pady=(0, 4))
        self._title = ttk.Label(
            heading, font="TkHeadingFont", text="Heart rate (bpm)"
        )
        self._title.pack(side="left", padx=(0, 12))
        background = ttk.Style(self).lookup("TFrame", "background")
        for _, name, color in _HEART_RATE_SERIES:
            swatch = tk.Canvas(
                heading,
                width=16,
                height=9,
                background=background,
                highlightthickness=0,
            )
            swatch.create_line(0, 4, 16, 4, fill=color, width=2)
            swatch.create_oval(5, 1, 11, 7, fill=color, outline="")
            swatch.pack(side="left", padx=(0, 4))
            ttk.Label(heading, text=name).pack(side="left", padx=(0, 9))
        self._canvas = tk.Canvas(
            self,
            width=1,
            height=1,
            background="#f7f9fc",
            highlightthickness=0,
            takefocus=True,
        )
        self._canvas.pack(fill="both", expand=True)
        self._canvas.bind("<Configure>", lambda _: self._draw())
        self._canvas.bind("<Button-1>", self._choose_day)
        self._canvas.bind(
            "<Left>", lambda _: self._select_day(self._selected - 1)
        )
        self._canvas.bind(
            "<Right>", lambda _: self._select_day(self._selected + 1)
        )
        self._details = ttk.Label(self)
        self._details.pack(anchor="w", pady=(3, 0))
        self._font = font.nametofont("TkDefaultFont", root=self)
        self._left = self._font.measure("00:00") + 16
        self._dates: tuple[date, ...] = ()
        self._readings: dict[date, DailyHeartRate] = {}
        self._selected = 0

    def load(
        self, period: tuple[date, date], readings: dict[date, DailyHeartRate]
    ) -> None:
        """Show daily readings with gaps for missing measurements."""
        start, end = period
        dates = tuple(
            start + timedelta(days=offset)
            for offset in range((end - start).days + 1)
        )
        selected = (
            self._selected
            if dates == self._dates
            else (max(readings, default=start) - start).days
        )
        self._dates = dates
        self._readings = readings
        self._title.configure(text=f"Heart rate (bpm) · {start} to {end}")
        self._select_day(selected)

    def _select_day(self, index: int) -> None:
        if not self._dates:
            return
        self._selected = min(max(0, index), len(self._dates) - 1)
        day = self._dates[self._selected]
        reading = self._readings.get(day)
        details = [day.isoformat()]
        for field, name, _ in _HEART_RATE_SERIES:
            value = getattr(reading, field, None)
            details.append(
                f"{name} {value:g} bpm" if value is not None else f"{name} --"
            )
        self._details.configure(text=" · ".join(details))
        self._draw()

    def _choose_day(self, event: tk.Event) -> None:
        right = self._canvas.winfo_width() - _PLOT_RIGHT_MARGIN
        if self._dates and self._left <= event.x < right:
            spacing = (right - self._left) / len(self._dates)
            self._canvas.focus_set()
            self._select_day(int((event.x - self._left) / spacing))

    def _draw(self) -> None:
        canvas = self._canvas
        canvas.delete("all")
        width, height = canvas.winfo_width(), canvas.winfo_height()
        line_height = self._font.metrics("linespace")
        left, right = self._left, width - _PLOT_RIGHT_MARGIN
        top, bottom = line_height // 2 + 2, height - line_height - 4
        if right <= left or bottom <= top:
            return
        center = (left + right) / 2, (top + bottom) / 2
        if not self._dates:
            canvas.create_text(*center, text="No data loaded", fill="#44546a")
            return

        spacing = (right - left) / len(self._dates)
        selection_x = left + self._selected * spacing
        canvas.create_rectangle(
            selection_x,
            top,
            selection_x + spacing,
            height,
            fill="#e8f1fb",
            outline="",
        )
        _calendar_labels(
            canvas, self._font, self._dates, left, spacing, bottom
        )
        values = [
            value
            for reading in self._readings.values()
            for value in (reading.resting, reading.highest)
            if value is not None
        ]
        if not values:
            canvas.create_text(
                *center, text="No heart rate readings", fill="#44546a"
            )
            return

        low = max(0, math.floor((min(values) - 1) / 5) * 5)
        high = math.ceil((max(values) + 1) / 5) * 5
        tick_count = min(4, max(1, (bottom - top) // (line_height + 3)))
        step = 5 * max(1, math.ceil((high - low) / (5 * tick_count)))
        high = low + math.ceil((high - low) / step) * step

        def y_at(bpm: int | float) -> float:
            return bottom - (bpm - low) * (bottom - top) / (high - low)

        for tick in range(low, high + step, step):
            y = y_at(tick)
            canvas.create_line(left, y, right, y, fill="#d9e3ef")
            canvas.create_text(
                left - 7,
                y,
                text=str(tick),
                anchor="e",
                fill="#44546a",
                tags="bpm_tick",
            )

        for field, _, color in _HEART_RATE_SERIES:
            previous = None
            for index, day in enumerate(self._dates):
                reading = getattr(self._readings.get(day), field, None)
                if reading is None:
                    previous = None
                    continue
                x, y = left + (index + 0.5) * spacing, y_at(reading)
                if previous is not None:
                    canvas.create_line(
                        *previous,
                        x,
                        y,
                        fill=color,
                        width=2,
                        tags=("heart_rate_line", field),
                    )
                canvas.create_oval(
                    x - 3,
                    y - 3,
                    x + 3,
                    y + 3,
                    fill=color,
                    outline="#ffffff",
                    tags=("heart_rate_point", field),
                )
                previous = (x, y)


class SleepCharts(ttk.Frame):
    """Keep both charts readable when the Sleep tab is short."""

    def __init__(self, parent: ttk.Frame) -> None:
        """Place both charts in a scrollable viewport."""
        super().__init__(parent)
        # The tab allocates this frame. Toggling the scrollbar must
        # not change the size requested from the notebook.
        self.grid_propagate(False)
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        viewport = tk.Canvas(
            self,
            width=1,
            height=1,
            highlightthickness=0,
            yscrollincrement=1,
            background=ttk.Style(self).lookup("TFrame", "background"),
        )
        viewport.grid(row=0, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(
            self, orient="vertical", command=viewport.yview
        )
        viewport.configure(yscrollcommand=scrollbar.set)
        panel = ttk.Frame(viewport)
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(0, weight=3, minsize=148)
        panel.rowconfigure(1, weight=1, minsize=100)
        window = viewport.create_window(0, 0, window=panel, anchor="nw")
        self._sleep = MonthlySleepChart(panel)
        self.heading = self._sleep.heading
        self._sleep.grid(row=0, column=0, sticky="nsew", pady=(0, 8))
        self._heart_rate = HeartRateChart(panel)
        self._heart_rate.grid(row=1, column=0, sticky="nsew")

        def resize(event: tk.Event) -> None:
            minimum = panel.winfo_reqheight()
            height = max(minimum, event.height)
            viewport.itemconfigure(window, width=event.width, height=height)
            viewport.configure(scrollregion=(0, 0, event.width, height))
            if height > event.height:
                scrollbar.grid(row=0, column=1, sticky="ns")
            else:
                scrollbar.grid_remove()

        def scroll(event: tk.Event) -> None:
            if viewport.yview() != (0.0, 1.0):
                direction = -1 if event.delta > 0 else 1
                viewport.yview_scroll(
                    direction * 16 * max(1, abs(event.delta) // 120), "units"
                )

        def scroll_month(event: tk.Event) -> str:
            scroll(event)
            return "break"

        viewport.bind("<Configure>", resize)
        self.heading.selector.bind("<MouseWheel>", scroll_month)
        for widget in (
            viewport,
            panel,
            self._sleep._canvas,
            self._heart_rate._canvas,
        ):
            widget.bind("<MouseWheel>", scroll)

    def load_sleep(
        self, period: tuple[date, date], nights: dict[date, SleepNight]
    ) -> None:
        """Change only the sleep chart's date range."""
        self._sleep.load(period, nights)

    def load(
        self,
        period: tuple[date, date],
        nights: dict[date, SleepNight],
        heart_rates: dict[date, DailyHeartRate],
        *,
        heart_rate_period: tuple[date, date] | None = None,
    ) -> None:
        """Refresh both charts using their own date ranges."""
        self.load_sleep(period, nights)
        self._heart_rate.load(heart_rate_period or period, heart_rates)
