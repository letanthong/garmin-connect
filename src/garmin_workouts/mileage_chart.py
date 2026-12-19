"""Charts for weekly mileage and activity duration."""

from __future__ import annotations

import math
import tkinter as tk
from calendar import day_abbr
from dataclasses import dataclass
from datetime import date, timedelta
from tkinter import font, ttk

from .chart_heading import ChartHeading
from .summary_indicators import ACTIVITY_COLORS

type MileageSeries = tuple[float | None, ...]

ACTIVITY_DURATION_SPORTS = tuple(ACTIVITY_COLORS)
_DISTANCE_COLOR = "#185ca5"
_DURATION_COLOR = "#a34a15"


@dataclass(frozen=True)
class WeeklyMileageSeries:
    """Cumulative distances and durations by day of the week."""

    distance_km: MileageSeries = ()
    duration_seconds: MileageSeries = ()
    week_start: date | None = None

    @property
    def day_count(self) -> int:
        """Count days represented by either series."""
        return max(len(self.distance_km), len(self.duration_seconds))


@dataclass(frozen=True)
class WeeklyActivityTime:
    """Activity durations by sport for a full or partial week."""

    start: date
    end: date
    sport_seconds: tuple[int | float, ...] | None = None

    @property
    def total_seconds(self) -> int | float | None:
        """Sum all sport durations, or return None for missing data."""
        return (
            sum(self.sport_seconds) if self.sport_seconds is not None else None
        )


def _distance_tick(distance: float) -> str:
    return f"{distance:g} km"


def _distance_step(largest_distance: float) -> float:
    interval = max(largest_distance, 0.3) / 3
    magnitude = 10 ** math.floor(math.log10(interval))
    return next(
        multiple * magnitude
        for multiple in (1, 2, 2.5, 5, 10)
        if multiple * magnitude >= interval
    )


def _duration_tick(seconds: float) -> str:
    hours, minutes = divmod(int(seconds) // 60, 60)
    return f"{hours:02d}:{minutes:02d}"


def _duration_step(interval: float) -> int:
    return next(
        (
            seconds
            for seconds in (60, 120, 300, 600, 900, 1800, 3600)
            if seconds >= interval
        ),
        math.ceil(interval / 3600) * 3600,
    )


class WeeklyMileageChart(ttk.Frame):
    """Show one sport's cumulative totals for a selected day."""

    def __init__(self, parent: ttk.Frame, sport: str) -> None:
        """Set up the sport chart and day selection controls."""
        super().__init__(parent)
        heading = ttk.Frame(self)
        heading.pack(fill="x")
        self._title = ttk.Label(
            heading, text=f"{sport} this week", font="TkHeadingFont"
        )
        self._title.pack(side="left")
        self._date_status = ttk.Label(heading, foreground="#44546a")
        self._date_status.pack(side="right")
        legend = ttk.Frame(self)
        legend.pack(fill="x", pady=(0, 4))
        self._duration_status = ttk.Label(legend, foreground=_DURATION_COLOR)
        self._duration_status.pack(side="right")
        self._distance_status = ttk.Label(legend, foreground=_DISTANCE_COLOR)
        self._distance_status.pack(side="left")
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
        self._label_font = font.nametofont("TkDefaultFont", root=self)
        self._totals = WeeklyMileageSeries()
        self._selected = 0
        self._day_axis: tuple[int, float] | None = None

    def load(self, totals: WeeklyMileageSeries) -> None:
        """Refresh totals and follow the latest day when selected."""
        follow_latest = (
            not self._totals.day_count
            or self._totals.week_start != totals.week_start
            or self._selected == self._totals.day_count - 1
        )
        self._totals = totals
        self._select_day(
            totals.day_count - 1 if follow_latest else self._selected
        )

    def _select_day(self, index: int) -> None:
        totals = self._totals
        self._selected = min(max(0, index), max(0, totals.day_count - 1))
        distance = (
            totals.distance_km[self._selected]
            if self._selected < len(totals.distance_km)
            else None
        )
        duration = (
            totals.duration_seconds[self._selected]
            if self._selected < len(totals.duration_seconds)
            else None
        )
        distance_text = (
            "Distance --"
            if distance is None
            else f"Distance {distance:.2f} km"
        )
        self._distance_status.configure(
            text=distance_text if totals.distance_km else ""
        )
        self._duration_status.configure(
            text="Duration --"
            if duration is None
            else f"Duration {_duration_tick(duration)}"
        )
        self._draw()

    def _choose_day(self, event: tk.Event) -> None:
        if self._day_axis is None:
            return
        left, spacing = self._day_axis
        position = (event.x - left) / spacing
        day = math.floor(position + 0.5)
        if 0 <= day < self._totals.day_count:
            self._canvas.focus_set()
            self._select_day(day)

    def _draw(self) -> None:
        canvas = self._canvas
        canvas.delete("all")
        self._day_axis = None
        width, height = canvas.winfo_width(), canvas.winfo_height()
        if width <= 1 or height <= 1:
            return
        totals = self._totals
        if not totals.day_count:
            self._date_status.configure(text="")
            canvas.create_text(
                width / 2, height / 2, text="No data loaded", fill="#44546a"
            )
            return
        if totals.week_start is not None:
            day = totals.week_start + timedelta(days=self._selected)
            date_text = day.isoformat()
            if (
                self._title.winfo_reqwidth()
                + self._label_font.measure(date_text)
                + 6
                > width
            ):
                date_text = f"{day:%m-%d}"
            self._date_status.configure(text=date_text)
        else:
            self._date_status.configure(text="")
        distances = totals.distance_km
        durations = totals.duration_seconds
        largest_distance = max(
            (value for value in distances if value is not None), default=None
        )
        longest_duration = max(
            (value for value in durations if value is not None), default=None
        )
        distance_step = _distance_step(largest_distance or 0)
        duration_step = _duration_step((longest_duration or 0) / 3)
        left = (
            self._label_font.measure(_distance_tick(distance_step * 3)) + 16
            if distances
            else self._label_font.measure(day_abbr[0]) // 2 + 6
        )
        right = (
            width
            - self._label_font.measure(_duration_tick(duration_step * 3))
            - 16
        )
        label_height = self._label_font.metrics("linespace")
        top, bottom = label_height // 2 + 2, height - label_height - 3
        if right <= left or bottom <= top:
            return
        spacing = (right - left) / 6
        self._day_axis = (left, spacing)
        selected_x = left + self._selected * spacing
        canvas.create_rectangle(
            max(left, selected_x - spacing / 2),
            top,
            min(right, selected_x + spacing / 2),
            height,
            fill="#e8f1fb",
            outline="",
            tags="selected_day",
        )
        canvas.create_line(
            right, top, right, bottom, fill="#d9e3ef", tags="duration_axis"
        )
        for tick in range(0, 4, 1 if bottom - top >= 48 else 3):
            y = bottom - (bottom - top) * tick / 3
            canvas.create_line(left, y, right, y, fill="#d9e3ef", tags="grid")
            if distances:
                canvas.create_text(
                    left - 8,
                    y,
                    text=_distance_tick(tick * distance_step),
                    anchor="e",
                    fill=_DISTANCE_COLOR,
                    tags="distance_tick",
                )
            canvas.create_text(
                right + 8,
                y,
                text=_duration_tick(tick * duration_step),
                anchor="w",
                fill=_DURATION_COLOR,
                tags="duration_tick",
            )
        days = tuple(day_abbr)
        if spacing < max(map(self._label_font.measure, days)) + 2:
            days = tuple(day[:2] for day in days)
        label_step = (
            1 if spacing >= max(map(self._label_font.measure, days)) + 2 else 2
        )
        for index in sorted(
            {*range(0, len(days), label_step), self._selected}
        ):
            if (
                index != self._selected
                and label_step > 1
                and abs(index - self._selected) == 1
            ):
                continue
            canvas.create_text(
                left + index * spacing,
                bottom + label_height // 2 + 2,
                text=days[index],
                fill="#153555" if index == self._selected else "#44546a",
                tags="weekday",
            )
        for values, step, color, tag, dash in (
            (distances, distance_step, _DISTANCE_COLOR, "distance", ()),
            (durations, duration_step, _DURATION_COLOR, "duration", (5, 3)),
        ):
            points = [
                (
                    left + index * spacing,
                    bottom - (bottom - top) * value / (step * 3),
                )
                for index, value in enumerate(values)
                if value is not None
            ]
            if len(points) > 1:
                canvas.create_line(
                    points, fill=color, width=2, dash=dash, tags=tag
                )
            for x, y in points:
                if tag == "duration":
                    canvas.create_rectangle(
                        x - 2,
                        y - 2,
                        x + 2,
                        y + 2,
                        outline=color,
                        tags="duration_day",
                    )
                else:
                    canvas.create_oval(
                        x - 3,
                        y - 3,
                        x + 3,
                        y + 3,
                        fill=color,
                        outline="",
                        tags="distance_day",
                    )
        if largest_distance is None and longest_duration is None:
            canvas.create_text(
                (left + right) / 2,
                (top + bottom) / 2,
                text="Daily data unavailable",
                fill="#44546a",
            )


class WeeklyActivityChart(ttk.Frame):
    """Show each sport's share of weekly activity time."""

    def __init__(self, parent: ttk.Frame) -> None:
        """Create the stacked chart and weekly readout."""
        super().__init__(parent)
        self.heading = ChartHeading(
            self,
            "Weekly activity duration (HH:mm)",
            "Last 52 weeks",
            "Year",
            {str(year): year for year in range(date.today().year, 1999, -1)},
        )
        self.heading.pack(fill="x", pady=(0, 4))
        legend = self.heading.legend
        for sport, color in ACTIVITY_COLORS.items():
            tk.Canvas(
                legend,
                width=9,
                height=9,
                background=color,
                highlightthickness=0,
            ).pack(side="left", padx=(0, 4))
            ttk.Label(legend, text=sport).pack(side="left", padx=(0, 10))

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
        self._canvas.bind("<Button-1>", self._choose_week)
        self._canvas.bind(
            "<Left>", lambda _: self._select_week(self._selected - 1)
        )
        self._canvas.bind(
            "<Right>", lambda _: self._select_week(self._selected + 1)
        )
        self._details = ttk.Label(self)
        self._details.pack(anchor="w", pady=(3, 0))
        self._label_font = font.nametofont("TkDefaultFont", root=self)
        self._left = self._label_font.measure("000:00") + 16
        self._weeks: tuple[WeeklyActivityTime, ...] = ()
        self._selected = 0

    def load(self, weeks: tuple[WeeklyActivityTime, ...]) -> None:
        """Keep the selected week when the date range is unchanged."""
        self.heading.loaded_window = self.heading.selector.get()
        same_period = (
            weeks
            and self._weeks
            and weeks[0].start == self._weeks[0].start
            and weeks[-1].end == self._weeks[-1].end
        )
        self._weeks = weeks
        self._select_week(self._selected if same_period else len(weeks) - 1)

    def _select_week(self, index: int) -> None:
        if self._weeks:
            self._selected = min(max(0, index), len(self._weeks) - 1)
            week = self._weeks[self._selected]
            seconds = week.total_seconds
            duration = "--" if seconds is None else _duration_tick(seconds)
            details = [f"{week.start} to {week.end} | Total {duration}"]
            if week.sport_seconds is not None:
                details.extend(
                    f"{sport} {_duration_tick(value)}"
                    for sport, value in zip(
                        ACTIVITY_DURATION_SPORTS,
                        week.sport_seconds,
                        strict=True,
                    )
                )
            self._details.configure(text=" · ".join(details))
        else:
            self._details.configure(text="")
        self._draw()

    def _choose_week(self, event: tk.Event) -> None:
        right = self._canvas.winfo_width() - 12
        if self._weeks and self._left <= event.x < right:
            spacing = (right - self._left) / len(self._weeks)
            self._canvas.focus_set()
            self._select_week(int((event.x - self._left) / spacing))

    def _draw(self) -> None:
        canvas = self._canvas
        canvas.delete("all")
        width, height = canvas.winfo_width(), canvas.winfo_height()
        if width <= 1 or height <= 1:
            return
        if not self._weeks:
            canvas.create_text(
                width / 2, height / 2, text="No data loaded", fill="#44546a"
            )
            return

        left = self._left
        right = width - 12
        spacing = (right - left) / len(self._weeks)
        label_height = self._label_font.metrics("linespace")
        show_totals = (
            height >= 5 * label_height
            and spacing >= self._label_font.measure("000:00") + 4
        )
        top, bottom = label_height // 2 + 2, height - label_height - 3
        if show_totals:
            bottom -= label_height
        if right <= left or bottom <= top:
            return

        selected_x = left + self._selected * spacing
        canvas.create_rectangle(
            selected_x,
            top,
            selected_x + spacing,
            height,
            fill="#e8f1fb",
            outline="",
            tags="selected_week",
        )

        tick_count = min(4, max(1, (bottom - top) // (label_height + 3)))
        longest_week = max(week.total_seconds or 0 for week in self._weeks)
        tick_step = _duration_step(longest_week / tick_count)
        pixels_per_second = (bottom - top) / (tick_step * tick_count)
        for seconds in range(0, tick_step * tick_count + 1, tick_step):
            y = bottom - seconds * pixels_per_second
            canvas.create_line(left, y, right, y, fill="#d9e3ef", tags="grid")
            canvas.create_text(
                left - 8,
                y,
                text=_duration_tick(seconds),
                anchor="e",
                fill="#44546a",
                tags="duration_tick",
            )
        canvas.create_line(left, top, left, bottom, fill="#d9e3ef")

        half_bar = min(spacing * 0.36, 36)
        label_step = max(
            1, math.ceil((self._label_font.measure("12-31") + 4) / spacing)
        )
        for index, week in enumerate(self._weeks):
            x = left + (index + 0.5) * spacing
            if index % label_step == 0:
                canvas.create_text(
                    x,
                    bottom + 2,
                    text=f"{week.start:%m-%d}",
                    anchor="n",
                    fill="#44546a",
                    tags="week",
                )
            seconds = week.total_seconds
            if show_totals:
                canvas.create_text(
                    x,
                    bottom + label_height + 2,
                    text="--" if seconds is None else _duration_tick(seconds),
                    anchor="n",
                    fill="#44546a",
                    tags="weekly_total",
                )
            if not seconds:
                marker = "--" if seconds is None else "00:00"
                if spacing >= self._label_font.measure(marker) + 2:
                    canvas.create_text(
                        x,
                        bottom - 2,
                        text=marker,
                        anchor="s",
                        fill="#44546a",
                        tags="empty_week",
                    )
                continue
            y_bottom = bottom
            for sport, value in zip(
                ACTIVITY_DURATION_SPORTS, week.sport_seconds or (), strict=True
            ):
                if not value:
                    continue
                y_top = y_bottom - value * pixels_per_second
                canvas.create_rectangle(
                    x - half_bar,
                    y_top,
                    x + half_bar,
                    y_bottom,
                    fill=ACTIVITY_COLORS[sport],
                    outline="",
                    tags=("activity_segment", sport),
                )
                label = _duration_tick(value)
                if (
                    y_bottom - y_top >= label_height + 2
                    and self._label_font.measure(label) + 4 <= 2 * half_bar
                ):
                    canvas.create_text(
                        x,
                        (y_top + y_bottom) / 2,
                        text=label,
                        tags="segment_value",
                        fill="#252017"
                        if sport == "Weight training"
                        else "#ffffff",
                    )
                y_bottom = y_top
