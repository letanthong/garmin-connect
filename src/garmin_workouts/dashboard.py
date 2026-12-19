"""Read and display a small, local Garmin dashboard."""

from __future__ import annotations

import ctypes
import math
import queue
import threading
import tkinter as tk
from argparse import ArgumentTypeError
from calendar import monthrange
from collections.abc import Callable, Iterable, Iterator
from ctypes import wintypes
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from tkinter import font, ttk
from typing import Any, Literal

import requests
from garmin_personal_api import GarminPersonalApiError, HttpError

from .activity_chart import ActivityChart
from .activity_detail import (
    ActivityDetail,
    ActivityRef,
    RecordingError,
    read_activity_detail,
)
from .chart_heading import ChartWindow
from .cli import authenticated_client, discover_key, iso_date
from .date_picker import open_calendar
from .export import activity_id, iter_activities
from .mileage_chart import (
    ACTIVITY_DURATION_SPORTS,
    MileageSeries,
    WeeklyActivityChart,
    WeeklyActivityTime,
    WeeklyMileageChart,
    WeeklyMileageSeries,
)
from .sleep_chart import DailyHeartRate, SleepCharts, SleepNight
from .summary_indicators import (
    ActivityDurationIndicator,
    Percentages,
    SleepIndicator,
    Vo2Indicator,
    vo2_rating,
)
from .table_view import TableView
from .vo2_chart import Vo2Chart, Vo2History

UNAVAILABLE = "Not available"
VO2_MAX = "VO₂ max"
SLEEP = "Sleep"
WEEKLY_TOTALS = "Weekly totals"
WEEKLY_ACTIVITY_TIME = "Weekly activity time"
TODAYS_ACTIVITIES = "Today's activities"
TODAYS_STEPS = "Today's steps"
_WEIGHT_TRAINING = "Weight training"
_CHART_SPORTS = ("Running", "Cycling", _WEIGHT_TRAINING)
_MILEAGE_FILTERS = (
    ("Running", {"activity_type": "running"}),
    ("Cycling", {"activity_type": "cycling"}),
    (_WEIGHT_TRAINING, {"activity_subtype": "strength_training"}),
)
_ACTIVITY_CHART_WEEKS = 52
_TABLE_UNAVAILABLE = "--"
_PACE_ACTIVITY_TYPES = frozenset(
    {"running", "treadmill_running", "walking", "trail_running"}
)
_CYCLING_ACTIVITY_TYPES = frozenset({"cycling", "indoor_cycling"})
_SLEEP_FIELDS = (
    "sleepTimeSeconds",
    "deepSleepSeconds",
    "lightSleepSeconds",
    "remSleepSeconds",
    "awakeSleepSeconds",
)
_SLEEP_SUMMARY_DAYS = 31
_SLEEP_CHART_DAYS = 30

type ActivityRow = tuple[str, str, str, str, str, str, str, str]
type DateRange = tuple[str, str]
type MileageRow = tuple[str, str, str, str, str]
type SleepRow = tuple[str, ...]
type LoadTarget = Literal[
    "all",
    "activities",
    "detail",
    "sleep",
    "sleep_chart",
    "mileage",
    "mileage_chart",
    "vo2",
]


@dataclass(frozen=True)
class _ActivityHistory:
    period: DateRange
    rows: list[ActivityRow]
    references: dict[str, ActivityRef]


@dataclass(frozen=True)
class _MileageTotals:
    period: DateRange
    rows: list[MileageRow]
    weekly_series: dict[str, WeeklyMileageSeries]
    activity_groups: dict[int, str]
    chart_activities: dict[str, list[dict[str, Any]]]


@dataclass(frozen=True)
class _MileageReport:
    defaults: list[tuple[str, _MileageTotals]]
    custom: tuple[_MileageTotals, ...]
    weekly_series: dict[str, WeeklyMileageSeries]
    activity_weeks: tuple[WeeklyActivityTime, ...]


@dataclass(frozen=True)
class _StepUpdate:
    value: str


@dataclass(frozen=True)
class _SleepChartData:
    period: tuple[date, date]
    nights: dict[date, SleepNight]


@dataclass(frozen=True)
class _SleepReport:
    rows: list[SleepRow]
    heart_rate_period: tuple[date, date]
    chart_period: tuple[date, date]
    nights: dict[date, SleepNight]
    heart_rates: dict[date, DailyHeartRate]


@dataclass(frozen=True)
class _DashboardSnapshot:
    summary: dict[str, str]
    vo2_max: int | float | None
    vo2_history: Vo2History
    sleep_percentages: Percentages | None
    weekly_activity_percentages: Percentages | None
    weekly_activity_seconds: int | float | None
    activities: _ActivityHistory
    sleep: _SleepReport
    mileage: _MileageReport


def _parse_timestamp(value: str) -> datetime | None:
    if len(value) > len("YYYY-MM-DD"):
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            pass
    return None


def _format_timestamp(
    value: datetime | str | None,
    *,
    timespec: Literal["minutes", "seconds"] = "seconds",
) -> str:
    if isinstance(value, str):
        value = _parse_timestamp(value)
    if isinstance(value, datetime):
        return value.replace(tzinfo=None).isoformat(sep=" ", timespec=timespec)
    return UNAVAILABLE


def _sleep_boundary(record: dict[str, Any], boundary: str) -> datetime | None:
    for zone in ("Local", "GMT"):
        value = record.get(f"sleep{boundary}Timestamp{zone}")
        try:
            if type(value) is int or (
                isinstance(value, str) and value.isdecimal()
            ):
                milliseconds = int(value)
                if milliseconds <= 0:
                    continue
                # Garmin's Local milliseconds already encode local time.
                timestamp = datetime.fromtimestamp(milliseconds // 1000, UTC)
            else:
                timestamp = (
                    _parse_timestamp(value) if isinstance(value, str) else None
                )
            if timestamp is None:
                continue
            if zone == "GMT":
                if timestamp.tzinfo is None:
                    timestamp = timestamp.replace(tzinfo=UTC)
                timestamp = timestamp.astimezone()
        except (ValueError, OverflowError, OSError):
            continue
        return timestamp.replace(tzinfo=None)
    return None


def _sleep_timestamp(record: dict[str, Any], boundary: str) -> str:
    return _format_timestamp(
        _sleep_boundary(record, boundary), timespec="minutes"
    )


def _activity_type(activity: dict[str, Any]) -> str:
    value = activity.get("activityType")
    if isinstance(value, dict):
        value = value.get("typeKey")
    return str(value) if value else ""


def _measurement(value: Any) -> int | float | None:
    if type(value) in (int, float) and math.isfinite(value) and value >= 0:
        return value
    return None


def _format_duration(seconds: int | float | None) -> str:
    return (
        str(timedelta(seconds=int(seconds)))
        if seconds is not None
        else UNAVAILABLE
    )


def _activity_summary(activity: dict[str, Any]) -> str:
    name = activity.get("activityName") or UNAVAILABLE
    start = _format_timestamp(activity.get("startTimeLocal"))
    distance = _measurement(activity.get("distance"))
    distance_text = (
        f"{distance / 1000:.2f} km" if distance is not None else UNAVAILABLE
    )
    duration = _format_duration(_measurement(activity.get("duration")))
    heart_rate = _measurement(activity.get("averageHR"))
    calories = _measurement(activity.get("calories"))
    calories_text = (
        f"{calories:g} kcal" if calories is not None else UNAVAILABLE
    )

    metrics = [f"Distance: {distance_text}", f"Duration: {duration}"]
    if heart_rate:
        metrics.append(f"Avg. heart rate: {heart_rate:g} bpm")
    metrics.append(f"Calories burned: {calories_text}")
    return f"{name} | {start}\n{' | '.join(metrics)}"


def _format_minute_duration(
    seconds: int | float | None, *, unavailable: str = UNAVAILABLE
) -> str:
    if seconds is None:
        return unavailable
    hours, minutes = divmod(int(seconds) // 60, 60)
    return f"{hours:02d}:{minutes:02d}"


def _sleep_durations(record: dict[str, Any]) -> tuple[str, ...]:
    return tuple(
        _format_minute_duration(_measurement(record.get(field)))
        for field in _SLEEP_FIELDS
    )


def _latest_sleep(records: list[Any]) -> dict[str, Any] | None:
    return max(
        (
            record
            for record in records
            if isinstance(record, dict)
            and isinstance(record.get("calendarDate"), str)
            and record["calendarDate"]
            and any(
                _measurement(record.get(field)) is not None
                for field in _SLEEP_FIELDS
            )
        ),
        key=lambda record: record["calendarDate"],
        default=None,
    )


def _sleep_percentages(sleep: dict[str, Any] | None) -> Percentages | None:
    if sleep is None:
        return None
    seconds = []
    for field in _SLEEP_FIELDS[1:]:
        value = _measurement(sleep.get(field))
        if value is None:
            return None
        seconds.append(value)
    total = sum(seconds)
    return tuple(value / total * 100 for value in seconds) if total else None


def _sleep_summary(sleep: dict[str, Any] | None) -> str:
    if sleep is None:
        return UNAVAILABLE

    total, deep, light, rem, awake = _sleep_durations(sleep)
    start = _sleep_timestamp(sleep, "Start")
    end = _sleep_timestamp(sleep, "End")
    return (
        f"Total time: {total} | Deep sleep: {deep} | REM: {rem}\n"
        f"Light sleep: {light} | Awake: {awake}\n"
        f"Start: {start} | End: {end}"
    )


def _daily_heart_rate(client: Any, day: date) -> DailyHeartRate | None:
    try:
        data = client.get_daily_heart_rate(day)
    except HttpError as exc:
        if exc.status_code == 404:
            return None
        raise
    if data is None:
        return None
    if not isinstance(data, dict):
        raise ValueError("Unexpected daily heart rate data from Garmin")
    resting = _measurement(data.get("restingHeartRate")) or None
    highest = _measurement(data.get("maxHeartRate")) or None
    return (
        DailyHeartRate(resting, highest)
        if resting is not None or highest is not None
        else None
    )


def _sleep_history(
    by_date: dict[str, dict[str, Any]],
    start: date,
    end: date,
    heart_rates: dict[date, DailyHeartRate],
) -> list[SleepRow]:
    rows = []
    for offset in range((end - start).days + 1):
        day = end - timedelta(days=offset)
        date_text = day.isoformat()
        record = by_date.get(date_text, {})
        reading = heart_rates.get(day)
        resting = reading.resting if reading else None
        values = (
            _sleep_timestamp(record, "Start"),
            _sleep_timestamp(record, "End"),
            *_sleep_durations(record),
            f"{resting:g}" if resting is not None else UNAVAILABLE,
        )
        rows.append(
            (
                date_text,
                *(
                    _TABLE_UNAVAILABLE if value == UNAVAILABLE else value
                    for value in values
                ),
            )
        )
    return rows


def _format_pace(speed: int | float | None) -> str:
    if not speed:
        return _TABLE_UNAVAILABLE
    seconds_per_km = 1000 / speed
    if not 0 < seconds_per_km < math.inf:
        return _TABLE_UNAVAILABLE
    minutes, seconds = divmod(round(seconds_per_km), 60)
    return f"{minutes:02d}:{seconds:02d}"


def _format_speed(speed: int | float | None) -> str:
    return f"{speed * 3.6:.2f}" if speed is not None else _TABLE_UNAVAILABLE


def _format_activity_pair(average: str, maximum: str) -> str:
    if average == maximum == _TABLE_UNAVAILABLE:
        return _TABLE_UNAVAILABLE
    return f"{average}/{maximum}"


def _activity_row(activity: dict[str, Any]) -> ActivityRow:
    start = _format_timestamp(
        activity.get("startTimeLocal"), timespec="minutes"
    )
    activity_type = _activity_type(activity)
    duration = _measurement(activity.get("duration"))
    distance = _measurement(activity.get("distance"))
    average_hr = _measurement(activity.get("averageHR"))
    max_hr = _measurement(activity.get("maxHR"))
    heart_rate = _format_activity_pair(
        f"{average_hr:g}" if average_hr else _TABLE_UNAVAILABLE,
        f"{max_hr:g}" if max_hr else _TABLE_UNAVAILABLE,
    )
    calories = _measurement(activity.get("calories"))
    average_speed = _measurement(activity.get("averageSpeed"))
    if not average_speed and distance and duration:
        average_speed = _measurement(distance / duration)
    max_speed = _measurement(activity.get("maxSpeed"))
    pace_pair = speed_pair = _TABLE_UNAVAILABLE
    if activity_type in _PACE_ACTIVITY_TYPES:
        pace_pair = _format_activity_pair(
            _format_pace(average_speed), _format_pace(max_speed)
        )
    else:
        average = (
            _format_speed(average_speed)
            if activity_type in _CYCLING_ACTIVITY_TYPES
            else _TABLE_UNAVAILABLE
        )
        speed_pair = _format_activity_pair(average, _format_speed(max_speed))
    return (
        start if start != UNAVAILABLE else _TABLE_UNAVAILABLE,
        str(activity.get("activityName") or _TABLE_UNAVAILABLE),
        _format_minute_duration(duration, unavailable=_TABLE_UNAVAILABLE),
        f"{distance / 1000:.2f}"
        if distance is not None
        else _TABLE_UNAVAILABLE,
        heart_rate,
        f"{calories:g}" if calories is not None else _TABLE_UNAVAILABLE,
        pace_pair,
        speed_pair,
    )


def _parse_date_range(start: str, end: str) -> DateRange | None:
    start, end = start.strip(), end.strip()
    if not start and not end:
        return None
    if not start or not end:
        raise ValueError("Enter both a start date and an end date.")
    try:
        start, end = iso_date(start), iso_date(end)
    except ArgumentTypeError as exc:
        raise ValueError("Enter valid dates in YYYY-MM-DD format.") from exc
    if start > end:
        raise ValueError("Start date must be on or before end date.")
    return start, end


def _calendar_week(today: date) -> DateRange:
    monday = today - timedelta(days=today.weekday())
    return monday.isoformat(), today.isoformat()


def _activity_history(
    period: DateRange, records: Iterable[dict[str, Any]]
) -> _ActivityHistory:
    rows = []
    references = {}
    for record in records:
        row = _activity_row(record)
        identifier = activity_id(record["activityId"])
        rows.append(row)
        raw_start = record.get("startTimeGMT")
        start = (
            _parse_timestamp(raw_start) if isinstance(raw_start, str) else None
        )
        references[str(identifier)] = ActivityRef(
            identifier,
            f"{row[1]} · {row[0]}",
            _activity_type(record),
            start.replace(tzinfo=UTC) if start else None,
        )
    return _ActivityHistory(period, rows, references)


def _fetch_activity_history(
    client: Any, today: date, activity_range: DateRange | None
) -> _ActivityHistory:
    period = activity_range or _calendar_week(today)
    return _activity_history(period, _activities_in_period(client, period))


def _activities_in_period(
    client: Any, period: DateRange
) -> Iterator[dict[str, Any]]:
    start, end = period
    return iter_activities(client, start_date=start, end_date=end)


def _weekly_activity_duration(
    client: Any,
    period: DateRange,
    activities: Iterable[dict[str, Any]],
    activity_groups: dict[int, str],
) -> tuple[int | float | None, Percentages | None]:
    durations = {}
    for activity in activities:
        if activity.get("isParent") is True:
            continue
        duration = _measurement(activity.get("duration"))
        if duration is None:
            return None, None
        durations[activity_id(activity.get("activityId"))] = duration
    total = sum(durations.values())
    if not total:
        return total, None

    groups = activity_groups.copy()
    if any(
        durations[identifier]
        for identifier in durations.keys() - groups.keys()
    ):
        start, end = period
        for activity in iter_activities(
            client, start_date=start, end_date=end, activity_type="swimming"
        ):
            groups.setdefault(
                activity_id(activity.get("activityId")), "Swimming"
            )
    group_seconds: dict[str, int | float] = dict.fromkeys(
        ("Running", "Cycling", "Swimming", "Other"), 0
    )
    for identifier, duration in durations.items():
        group_seconds[groups.get(identifier, "Other")] += duration
    return total, tuple(
        seconds / total * 100 for seconds in group_seconds.values()
    )


def _accumulated_mileage(
    period: DateRange,
    activities: list[dict[str, Any]],
    field: str,
    *,
    divisor: int = 1,
) -> MileageSeries:
    start, end = map(date.fromisoformat, period)
    daily: dict[str, int | float | None] = {
        (start + timedelta(days=offset)).isoformat(): 0
        for offset in range((end - start).days + 1)
    }
    for activity in activities:
        timestamp = activity.get("startTimeLocal")
        day = timestamp[:10] if isinstance(timestamp, str) else ""
        if day not in daily:
            return (None,) * len(daily)
        value = _measurement(activity.get(field))
        subtotal = daily[day]
        daily[day] = (
            subtotal + value
            if subtotal is not None and value is not None
            else None
        )

    cumulative = []
    total: int | float | None = 0
    for value in daily.values():
        total = (
            total + value if total is not None and value is not None else None
        )
        cumulative.append(total / divisor if total is not None else None)
    return tuple(cumulative)


def _activity_chart_period(
    today: date,
    selection: DateRange | None = None,
    window: ChartWindow[int] = "custom",
) -> DateRange:
    if isinstance(window, int):
        start = date(window, 1, 1)
        end = min(today, date(window, 12, 31))
        return start.isoformat(), end.isoformat()
    start, end = (
        map(date.fromisoformat, selection)
        if window == "custom" and selection is not None
        else (date.min, today)
    )
    last_monday = end - timedelta(days=end.weekday())
    earliest = date.fromordinal(
        max(1, last_monday.toordinal() - (_ACTIVITY_CHART_WEEKS - 1) * 7)
    )
    return max(start, earliest).isoformat(), end.isoformat()


def _weekly_activity_time(
    period: DateRange, activities: dict[str, Iterable[dict[str, Any]]]
) -> tuple[WeeklyActivityTime, ...]:
    start, end = map(date.fromisoformat, period)
    first_monday = start - timedelta(days=start.weekday())
    week_count = (end - first_monday).days // 7 + 1
    weekly: list[list[int | float] | None] = [
        [0] * len(ACTIVITY_DURATION_SPORTS) for _ in range(week_count)
    ]
    unplaced_activity = False
    seen: set[int] = set()
    for sport_index, sport in enumerate(ACTIVITY_DURATION_SPORTS):
        for activity in activities[sport]:
            if activity.get("isParent") is True:
                continue
            identifier = activity_id(activity.get("activityId"))
            if identifier in seen:
                continue
            seen.add(identifier)
            timestamp = activity.get("startTimeLocal")
            local_start = (
                _parse_timestamp(timestamp)
                if isinstance(timestamp, str)
                else None
            )
            if local_start is None:
                unplaced_activity = True
                continue
            day = local_start.date()
            if start <= day <= end:
                week_index = (day - first_monday).days // 7
                durations = weekly[week_index]
                duration = _measurement(activity.get("duration"))
                if duration is None:
                    weekly[week_index] = None
                elif durations is not None:
                    durations[sport_index] += duration

    result = []
    for index, durations in enumerate(weekly):
        monday = first_monday + timedelta(weeks=index)
        week_start = max(start, monday)
        week_end = monday + timedelta(days=min(6, (end - monday).days))
        sport_seconds = (
            tuple(durations)
            if durations is not None and not unplaced_activity
            else None
        )
        result.append(WeeklyActivityTime(week_start, week_end, sport_seconds))
    return tuple(result)


def _fetch_mileage(
    client: Any,
    period: DateRange,
    *,
    track_weekly_series: bool = False,
    track_activity_chart: bool = False,
) -> _MileageTotals:
    start, end = period
    rows: list[MileageRow] = []
    weekly_series: dict[str, WeeklyMileageSeries] = {}
    activity_groups: dict[int, str] = {}
    chart_activities: dict[str, list[dict[str, Any]]] = {}
    for label, filters in _MILEAGE_FILTERS:
        totals: dict[str, int | float | None] = dict.fromkeys(
            ("distance", "duration", "calories"), 0
        )
        sport_activities = []
        count = 0
        for activity in iter_activities(
            client, start_date=start, end_date=end, **filters
        ):
            if activity.get("isParent") is True:
                continue
            if track_weekly_series or track_activity_chart:
                sport_activities.append(activity)
            if track_weekly_series and label != _WEIGHT_TRAINING:
                activity_groups.setdefault(
                    activity_id(activity.get("activityId")), label
                )
            count += 1
            for field, subtotal in totals.items():
                value = _measurement(activity.get(field))
                totals[field] = (
                    subtotal + value
                    if subtotal is not None and value is not None
                    else None
                )

        distance = totals["distance"]
        distance_text = (
            f"{distance / 1000:.2f}" if distance is not None else UNAVAILABLE
        )
        duration_text = _format_minute_duration(totals["duration"])
        calories = totals["calories"]
        calories_text = (
            f"{calories:g}" if calories is not None else UNAVAILABLE
        )
        rows.append(
            (label, str(count), duration_text, distance_text, calories_text)
        )
        if track_weekly_series:
            weekly_series[label] = WeeklyMileageSeries(
                distance_km=()
                if label == _WEIGHT_TRAINING
                else _accumulated_mileage(
                    period, sport_activities, "distance", divisor=1000
                ),
                duration_seconds=_accumulated_mileage(
                    period, sport_activities, "duration"
                ),
                week_start=date.fromisoformat(start),
            )
        if track_weekly_series or track_activity_chart:
            chart_activities[label] = sport_activities
    return _MileageTotals(
        period, rows, weekly_series, activity_groups, chart_activities
    )


def _fetch_activity_weeks(
    client: Any, period: DateRange, cached: _MileageTotals | None = None
) -> tuple[WeeklyActivityTime, ...]:
    start, end = period
    source: dict[str, Iterable[dict[str, Any]]] = {
        "Swimming": iter_activities(
            client, start_date=start, end_date=end, activity_type="swimming"
        )
    }
    if cached is not None:
        source.update(cached.chart_activities)
    else:
        for sport, filters in _MILEAGE_FILTERS:
            source[sport] = iter_activities(
                client, start_date=start, end_date=end, **filters
            )
    return _weekly_activity_time(period, source)


def _fetch_mileage_report(
    client: Any,
    today: date,
    custom_ranges: tuple[DateRange, ...] = (),
    weekly_mileage: _MileageTotals | None = None,
    *,
    mileage_window: ChartWindow[int] = "custom",
) -> _MileageReport:
    year_start = today.replace(month=1, day=1)
    last_year_end = year_start - timedelta(days=1)
    end = today.isoformat()
    week = _calendar_week(today)
    chart_period = _activity_chart_period(
        today, custom_ranges[-1] if custom_ranges else None, mileage_window
    )
    year_to_date = (year_start.isoformat(), end)
    periods = (
        ("Weekly", week),
        ("Monthly", (today.replace(day=1).isoformat(), end)),
        ("Year to date", year_to_date),
        (
            "Annual",
            (
                last_year_end.replace(month=1, day=1).isoformat(),
                last_year_end.isoformat(),
            ),
        ),
    )
    if weekly_mileage is None:
        weekly_mileage = _fetch_mileage(client, week, track_weekly_series=True)
    totals_by_period = {week: weekly_mileage}

    def totals_for(period: DateRange) -> _MileageTotals:
        if period not in totals_by_period:
            totals_by_period[period] = _fetch_mileage(
                client, period, track_activity_chart=period == chart_period
            )
        return totals_by_period[period]

    defaults = [(name, totals_for(period)) for name, period in periods]
    custom = tuple(totals_for(period) for period in custom_ranges)
    return _MileageReport(
        defaults=defaults,
        custom=custom,
        weekly_series=weekly_mileage.weekly_series,
        activity_weeks=_fetch_activity_weeks(
            client, chart_period, totals_by_period.get(chart_period)
        ),
    )


def _weekly_totals_text(mileage: _MileageTotals) -> str:
    start, end = mileage.period
    lines = [f"{start} to {end}"]
    for label, _, duration, distance, calories in mileage.rows:
        distance_text = (
            f"Distance: {UNAVAILABLE}"
            if distance == UNAVAILABLE
            else f"{distance} km"
        )
        calories_text = (
            UNAVAILABLE if calories == UNAVAILABLE else f"{calories} kcal"
        )
        lines.append(
            f"{label}: {distance_text} | Duration: {duration} "
            f"| Calories burned: {calories_text}"
        )
    return "\n".join(lines)


def _fetch_sleep_summaries(client: Any, start: date, end: date) -> list[Any]:
    records = []
    for offset in range(0, (end - start).days + 1, _SLEEP_SUMMARY_DAYS):
        chunk_start = start + timedelta(days=offset)
        chunk_end = chunk_start + timedelta(
            days=min(_SLEEP_SUMMARY_DAYS - 1, (end - chunk_start).days)
        )
        chunk = client.get_daily_sleep_summaries(chunk_start, chunk_end)
        if not isinstance(chunk, list):
            raise ValueError("Unexpected wellness data from Garmin")
        records.extend(chunk)
    return records


def _sleep_bounds(
    today: date, sleep_range: DateRange | None
) -> tuple[date, date]:
    start, end = sleep_range or _calendar_week(today)
    return date.fromisoformat(start), date.fromisoformat(end)


def _sleep_chart_period(
    today: date, sleep_range: DateRange | None, window: ChartWindow[date]
) -> tuple[date, date]:
    if window == "custom" and sleep_range is not None:
        start, end = _sleep_bounds(today, sleep_range)
        days = min((end - start).days + 1, _SLEEP_CHART_DAYS)
        return start, start + timedelta(days=days - 1)
    month = window if isinstance(window, date) else today
    last_day = monthrange(month.year, month.month)[1]
    return month.replace(day=1), month.replace(day=last_day)


def _sleep_records(
    client: Any,
    today: date,
    periods: list[tuple[date, date]],
    recent: list[Any] | None = None,
) -> dict[str, dict[str, Any]]:
    """Fetch each requested date once, skipping gaps between ranges."""
    records = list(recent) if recent is not None else []
    recent_start = today - timedelta(days=_SLEEP_SUMMARY_DAYS - 1)
    previous_end = None
    for start, end in sorted(periods, key=lambda period: period[0]):
        if previous_end is not None:
            if end <= previous_end:
                continue
            start = max(start, previous_end + timedelta(days=1))
        previous_end = end
        if recent is not None and end <= today:
            end = min(end, recent_start - timedelta(days=1))
        if start <= end:
            records.extend(_fetch_sleep_summaries(client, start, end))

    by_date: dict[str, dict[str, Any]] = {}
    for record in records:
        if isinstance(record, dict) and isinstance(
            record.get("calendarDate"), str
        ):
            by_date.setdefault(record["calendarDate"], record)
    return by_date


def _sleep_nights(
    by_date: dict[str, dict[str, Any]], chart_start: date, observed_end: date
) -> dict[date, SleepNight]:
    nights = {}
    for offset in range((observed_end - chart_start).days + 1):
        night = chart_start + timedelta(days=offset)
        if (record := by_date.get(night.isoformat())) is not None:
            nights[night] = SleepNight(
                start=_sleep_boundary(record, "Start"),
                end=_sleep_boundary(record, "End"),
                total_seconds=_measurement(record.get(_SLEEP_FIELDS[0])),
                stage_seconds=tuple(
                    _measurement(record.get(field))
                    for field in _SLEEP_FIELDS[1:]
                ),
            )
    return nights


def _fetch_sleep_chart(
    client: Any,
    today: date,
    sleep_range: DateRange | None,
    window: ChartWindow[date],
) -> _SleepChartData:
    period = _sleep_chart_period(today, sleep_range, window)
    observed = period[0], min(period[1], today)
    by_date = _sleep_records(client, today, [observed])
    return _SleepChartData(period, _sleep_nights(by_date, *observed))


def _fetch_sleep_report(
    client: Any,
    today: date,
    sleep_range: DateRange | None,
    *,
    recent: list[Any] | None = None,
    sleep_window: ChartWindow[date] = "custom",
) -> _SleepReport:
    start, end = _sleep_bounds(today, sleep_range)
    heart_period = _sleep_chart_period(today, sleep_range, "custom")
    chart_period = _sleep_chart_period(today, sleep_range, sleep_window)
    observed = chart_period[0], min(chart_period[1], today)
    fetch_start = min(start, heart_period[0])
    by_date = _sleep_records(
        client, today, [(fetch_start, end), observed], recent
    )
    heart_rates = {}
    for offset in range((end - fetch_start).days + 1):
        day = end - timedelta(days=offset)
        if (reading := _daily_heart_rate(client, day)) is not None:
            heart_rates[day] = reading
    return _SleepReport(
        rows=_sleep_history(by_date, start, end, heart_rates),
        chart_period=chart_period,
        heart_rate_period=heart_period,
        nights=_sleep_nights(by_date, *observed),
        heart_rates={
            day: reading
            for day, reading in heart_rates.items()
            if heart_period[0] <= day <= min(heart_period[1], today)
        },
    )


def _fetch_todays_steps(client: Any, today: date) -> str:
    date_text = today.isoformat()
    records = client.get_daily_steps(today, today)
    if not isinstance(records, list):
        raise ValueError("Unexpected daily step data from Garmin")
    for record in records:
        if (
            isinstance(record, dict)
            and record.get("calendarDate") == date_text
        ):
            count = record.get("totalSteps")
            if type(count) is int and count >= 0:
                return str(count)
    return UNAVAILABLE


def _fetch_vo2_history(client: Any, today: date, year: int) -> Vo2History:
    start = date(year, 1, 1)
    end = min(today, date(year, 12, 31))
    latest: dict[int, tuple[datetime, float]] = {}
    for activity in _activities_in_period(
        client, (start.isoformat(), end.isoformat())
    ):
        value = _measurement(activity.get("vO2MaxValue"))
        raw = activity.get("startTimeLocal")
        if value is None or not isinstance(raw, str):
            continue
        timestamp = _parse_timestamp(raw)
        if timestamp is None or not start <= timestamp.date() <= end:
            continue
        # Week 0 precedes the first Monday. Include week 53 in week 52.
        week = min(52, int(timestamp.strftime("%W")))
        local = timestamp.replace(tzinfo=None)
        if week not in latest or local > latest[week][0]:
            latest[week] = local, value
    return Vo2History(
        year, {week: value for week, (_, value) in latest.items()}
    )


def _fetch_summary(
    client: Any, today: date, sleep: dict[str, Any] | None, steps: str
) -> tuple[dict[str, str], _MileageTotals, int | float | None]:
    date_text = today.isoformat()
    vo2_max = None
    for activity in iter_activities(client):
        vo2_max = _measurement(activity.get("vO2MaxValue"))
        if vo2_max is not None:
            break
    vo2_text = (
        UNAVAILABLE
        if vo2_max is None
        else f"{vo2_max} mL/(kg·min) | {vo2_rating(vo2_max)}"
    )

    weekly_mileage = _fetch_mileage(
        client, _calendar_week(today), track_weekly_series=True
    )
    today_activities = "\n\n".join(
        _activity_summary(activity)
        for activity in iter_activities(
            client, start_date=date_text, end_date=date_text
        )
    )
    summary = {
        VO2_MAX: vo2_text,
        TODAYS_STEPS: steps,
        SLEEP: _sleep_summary(sleep),
        TODAYS_ACTIVITIES: today_activities or "No activities recorded today",
        WEEKLY_TOTALS: _weekly_totals_text(weekly_mileage),
    }
    return summary, weekly_mileage, vo2_max


def fetch_dashboard(client: Any, now: datetime) -> dict[str, str]:
    """Build the dashboard summary for the current local date."""
    today = now.date()
    sleep_data = _fetch_sleep_summaries(
        client, today - timedelta(days=_SLEEP_SUMMARY_DAYS - 1), today
    )
    summary, _, _ = _fetch_summary(
        client,
        today,
        _latest_sleep(sleep_data),
        _fetch_todays_steps(client, today),
    )
    return summary


def _fetch_snapshot(
    client: Any,
    now: datetime,
    activity_range: DateRange | None = None,
    sleep_range: DateRange | None = None,
    mileage_ranges: tuple[DateRange, ...] = (),
    *,
    steps: str | None = None,
    vo2_year: int | None = None,
    mileage_window: ChartWindow[int] = "custom",
    sleep_window: ChartWindow[date] = "custom",
) -> _DashboardSnapshot:
    today = now.date()
    summary_start = today - timedelta(days=_SLEEP_SUMMARY_DAYS - 1)
    sleep_data = _fetch_sleep_summaries(client, summary_start, today)
    week = _calendar_week(today)
    activity_period = activity_range or week
    activity_records = list(_activities_in_period(client, activity_period))
    activities = _activity_history(activity_period, activity_records)
    if steps is None:
        steps = _fetch_todays_steps(client, today)
    sleep = _latest_sleep(sleep_data)
    summary, weekly_mileage, vo2_max = _fetch_summary(
        client, today, sleep, steps
    )
    week_records = (
        activity_records
        if activity_period == week
        else _activities_in_period(client, week)
    )
    activity_seconds, activity_percentages = _weekly_activity_duration(
        client, week, week_records, weekly_mileage.activity_groups
    )
    summary[WEEKLY_ACTIVITY_TIME] = _format_minute_duration(activity_seconds)
    return _DashboardSnapshot(
        summary=summary,
        vo2_max=vo2_max,
        sleep_percentages=_sleep_percentages(sleep),
        weekly_activity_percentages=activity_percentages,
        weekly_activity_seconds=activity_seconds,
        activities=activities,
        sleep=_fetch_sleep_report(
            client,
            today,
            sleep_range,
            recent=sleep_data,
            sleep_window=sleep_window,
        ),
        mileage=_fetch_mileage_report(
            client,
            today,
            mileage_ranges,
            weekly_mileage,
            mileage_window=mileage_window,
        ),
        vo2_history=_fetch_vo2_history(client, today, vo2_year or today.year),
    )


def _show_summary_fields(
    parent: ttk.Frame, values: dict[str, tk.StringVar]
) -> tuple[Vo2Indicator, SleepIndicator, ActivityDurationIndicator, Vo2Chart]:
    canvas = tk.Canvas(
        parent,
        width=1,
        height=1,
        highlightthickness=0,
        background=ttk.Style(parent).lookup("TFrame", "background"),
        yscrollincrement=16,
    )
    scrollbar = ttk.Scrollbar(parent, orient="vertical", command=canvas.yview)
    canvas.configure(yscrollcommand=scrollbar.set)
    scrollbar.pack(side="right", fill="y")
    canvas.pack(side="left", fill="both", expand=True)
    panel = ttk.Frame(canvas)
    window = canvas.create_window(0, 0, window=panel, anchor="nw")
    panel.columnconfigure(1, weight=6, uniform="summary")
    panel.columnconfigure(2, weight=7, uniform="summary")
    panel.bind(
        "<Configure>",
        lambda _: canvas.configure(scrollregion=canvas.bbox(window)),
    )
    canvas.bind(
        "<Configure>",
        lambda event: canvas.itemconfigure(window, width=event.width),
    )

    def scroll(event: tk.Event) -> None:
        direction = -1 if event.delta > 0 else 1
        canvas.yview_scroll(
            direction * max(1, abs(event.delta) // 120), "units"
        )

    canvas.bind("<MouseWheel>", scroll)
    panel.bind("<MouseWheel>", scroll)
    vo2_indicator = Vo2Indicator(panel)
    vo2_chart = Vo2Chart(panel)
    vo2_chart.canvas.bind("<MouseWheel>", scroll)

    def scroll_year(event: tk.Event) -> str:
        scroll(event)
        return "break"

    vo2_chart.year.bind("<MouseWheel>", scroll_year)
    sleep_indicator = SleepIndicator(panel)
    activity_indicator = ActivityDurationIndicator(panel)
    indicators = {
        VO2_MAX: vo2_indicator,
        SLEEP: sleep_indicator,
        WEEKLY_ACTIVITY_TIME: activity_indicator,
    }

    def wrap_field(event: tk.Event) -> None:
        event.widget.configure(wraplength=max(1, min(470, event.width - 4)))

    row = 0
    for name, value in values.items():
        label = ttk.Label(panel, text=name + ":")
        label.grid(row=row, column=0, sticky="nw", padx=(0, 16), pady=5)
        field = ttk.Label(
            panel, textvariable=value, wraplength=470, justify="left"
        )
        field.grid(row=row, column=1, sticky="new", pady=5)
        field.bind("<Configure>", wrap_field)
        label.bind("<MouseWheel>", scroll)
        field.bind("<MouseWheel>", scroll)
        row += 1
        if name in indicators:
            indicator = indicators[name]
            indicator.grid(row=row, column=1, sticky="ew", pady=(0, 5))
            indicator.bind("<MouseWheel>", scroll)
            row += 1
    vo2_chart.grid(
        row=0, column=2, rowspan=row, sticky="ne", padx=(12, 0), pady=4
    )
    return vo2_indicator, sleep_indicator, activity_indicator, vo2_chart


def _tab_table(
    parent: ttk.Frame,
    columns: tuple[tuple[str, str, str], ...],
    *,
    row: int = 0,
    min_column_width: int | None = None,
) -> ttk.Treeview:
    parent.columnconfigure(0, weight=1)
    parent.rowconfigure(row, weight=1)
    keys = [key for key, _, _ in columns]
    table = ttk.Treeview(
        parent, columns=keys, show="headings", selectmode="browse"
    )
    for key, title, anchor in columns:
        table.heading(key, text=title, anchor=anchor)
        table.column(key, anchor=anchor)

    if min_column_width is not None:
        heading_font = font.Font(
            root=parent,
            font=ttk.Style(parent).lookup("Treeview.Heading", "font")
            or "TkHeadingFont",
        )
        minimum_width = max(
            min_column_width,
            max(heading_font.measure(title) for _, title, _ in columns) + 16,
        )
        for key in keys:
            table.column(
                key, width=minimum_width, minwidth=minimum_width, stretch=True
            )

        def balance_widths() -> None:
            # Redistribute rounding errors within Tk's allocated width.
            current = [table.column(key, "width") for key in keys]
            width, remainder = divmod(sum(current), len(keys))
            for index, key in enumerate(keys):
                target = width + (index < remainder)
                if target != current[index]:
                    table.column(key, width=target)

        table.bind(
            "<Configure>",
            lambda _event: table.after_idle(balance_widths),
            add="+",
        )
    vertical = ttk.Scrollbar(parent, orient="vertical", command=table.yview)
    horizontal = ttk.Scrollbar(
        parent, orient="horizontal", command=table.xview
    )
    table.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
    table.grid(row=row, column=0, sticky="nsew")
    vertical.grid(row=row, column=1, sticky="ns")
    horizontal.grid(row=row + 1, column=0, sticky="ew")
    return table


def _date_controls(
    parent: ttk.Frame,
    on_load: Callable[[DateRange | None], None],
    on_error: Callable[[str], None],
) -> tuple[ttk.Widget, ...]:
    fields = ttk.Frame(parent)
    fields.grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 6))

    def date_field(label: str) -> tuple[ttk.Entry, ttk.Button]:
        ttk.Label(fields, text=label).pack(side="left", padx=(0, 6))
        value = tk.StringVar(fields)
        entry = ttk.Entry(fields, width=12, textvariable=value)
        entry.pack(side="left", padx=(0, 4))

        def pick() -> None:
            try:
                selected = date.fromisoformat(iso_date(value.get().strip()))
            except ArgumentTypeError:
                selected = date.today()
            open_calendar(
                calendar_button,
                selected,
                lambda day: value.set(day.isoformat()),
                title=f"Choose {label.lower()}",
            )

        calendar_button = ttk.Button(
            fields, text="Calendar", width=8, command=pick
        )
        calendar_button.pack(side="left", padx=(0, 12))
        return entry, calendar_button

    start_entry, start_calendar = date_field("Start date")
    end_entry, end_calendar = date_field("End date")

    def load() -> None:
        try:
            selection = _parse_date_range(start_entry.get(), end_entry.get())
        except ValueError as exc:
            on_error(str(exc))
            return
        on_load(selection)

    button = ttk.Button(fields, text="Load", command=load)
    button.pack(side="left")
    return start_entry, start_calendar, end_entry, end_calendar, button


def _size_dashboard_window(root: tk.Tk) -> None:
    root.update_idletasks()
    left = top = 0
    available_width, available_height = (
        root.winfo_screenwidth(),
        root.winfo_screenheight(),
    )
    if root.tk.call("tk", "windowingsystem") == "win32":
        work_area = wintypes.RECT()
        # SPI_GETWORKAREA excludes the Windows taskbar.
        if ctypes.windll.user32.SystemParametersInfoW(
            0x0030, 0, ctypes.byref(work_area), 0
        ):
            left, top = work_area.left, work_area.top
            available_width = work_area.right - left
            available_height = work_area.bottom - top

    frame_width = round(root.winfo_fpixels("6p"))
    frame_height = round(root.winfo_fpixels("18p"))
    margin = round(root.winfo_fpixels("6p"))
    max_width = max(1, available_width - frame_width - margin)
    max_height = max(1, available_height - frame_height - 2 * margin)
    min_width, min_height = min(680, max_width), min(410, max_height)
    preferred_width, preferred_height = 1257, 737
    scale = min(
        round(root.winfo_fpixels("1i")) / 96,
        max_width / preferred_width,
        max_height / preferred_height,
    )
    width = max(min_width, round(preferred_width * scale))
    height = max(min_height, round(preferred_height * scale))
    x = left + (available_width - width - frame_width) // 2
    y = top + (available_height - height - frame_height) // 2
    root.minsize(min_width, min_height)
    root.geometry(f"{width}x{height}+{x}+{y}")


def run_dashboard(
    key_file: Path | None, timeout: float, refresh_token: bool
) -> None:
    """Open the desktop dashboard and run its event loop."""
    root = tk.Tk()
    root.withdraw()
    root.title("Garmin dashboard")
    frame = ttk.Frame(root, padding=18)
    frame.pack(fill="both", expand=True)
    actions = ttk.Frame(frame)
    actions.pack(fill="x")
    status = tk.StringVar(value="Last successful update: Never")
    message = tk.StringVar(value="Select Update to load your Garmin data.")
    mileage_report: _MileageReport | None = None
    activity_refs: dict[str, ActivityRef] = {}
    active_ranges: dict[str, DateRange | None] = {
        "activities": None,
        "sleep": None,
    }
    values = {
        name: tk.StringVar(value=UNAVAILABLE)
        for name in (
            VO2_MAX,
            TODAYS_STEPS,
            SLEEP,
            TODAYS_ACTIVITIES,
            WEEKLY_TOTALS,
            WEEKLY_ACTIVITY_TIME,
        )
    }
    results: queue.Queue[
        tuple[
            _DashboardSnapshot
            | _StepUpdate
            | _ActivityHistory
            | ActivityDetail
            | _MileageReport
            | tuple[WeeklyActivityTime, ...]
            | _SleepReport
            | _SleepChartData
            | Vo2History
            | None,
            str,
        ]
    ] = queue.Queue()
    progress = ttk.Progressbar(actions, mode="indeterminate", length=110)

    def worker(
        target: LoadTarget,
        ranges: dict[str, DateRange | None],
        selection: DateRange | None,
        previous_mileage: _MileageReport | None,
        vo2_year: int,
        mileage_window: ChartWindow[int],
        sleep_window: ChartWindow[date],
        activity: ActivityRef | None,
    ) -> None:
        try:
            key = discover_key(key_file)
            with authenticated_client(key, timeout, refresh_token) as client:
                now = datetime.now().astimezone()
                if target == "detail" and activity is not None:
                    data = read_activity_detail(
                        activity, client.download_activity(activity.identifier)
                    )
                elif target == "vo2":
                    data = _fetch_vo2_history(client, now.date(), vo2_year)
                elif target == "mileage_chart":
                    latest_range = (
                        previous_mileage.custom[-1].period
                        if previous_mileage and previous_mileage.custom
                        else None
                    )
                    period = _activity_chart_period(
                        now.date(), latest_range, mileage_window
                    )
                    data = _fetch_activity_weeks(client, period)
                elif target == "activities":
                    data = _fetch_activity_history(
                        client, now.date(), ranges["activities"]
                    )
                elif target == "sleep":
                    data = _fetch_sleep_report(
                        client, now.date(), ranges["sleep"]
                    )
                elif target == "sleep_chart":
                    data = _fetch_sleep_chart(
                        client, now.date(), ranges["sleep"], sleep_window
                    )
                elif target == "mileage":
                    if selection is not None and previous_mileage is not None:
                        chart_period = _activity_chart_period(
                            now.date(), selection
                        )
                        same_period = selection == chart_period
                        totals = _fetch_mileage(
                            client, selection, track_activity_chart=same_period
                        )
                        data = replace(
                            previous_mileage,
                            custom=(*previous_mileage.custom, totals),
                            activity_weeks=_fetch_activity_weeks(
                                client,
                                chart_period,
                                totals if same_period else None,
                            ),
                        )
                    else:
                        custom_ranges = (
                            (selection,) if selection is not None else ()
                        )
                        data = _fetch_mileage_report(
                            client, now.date(), custom_ranges
                        )
                else:
                    steps = _fetch_todays_steps(client, now.date())
                    results.put((_StepUpdate(steps), ""))
                    custom_ranges = (
                        tuple(
                            totals.period for totals in previous_mileage.custom
                        )
                        if previous_mileage is not None
                        else ()
                    )
                    data = _fetch_snapshot(
                        client,
                        now,
                        ranges["activities"],
                        ranges["sleep"],
                        custom_ranges,
                        steps=steps,
                        vo2_year=vo2_year,
                        mileage_window=mileage_window,
                        sleep_window=sleep_window,
                    )
            stamp = _format_timestamp(datetime.now().astimezone())
            results.put((data, stamp))
        except RecordingError as exc:
            results.put((None, str(exc)))
        except HttpError as exc:
            if target == "detail" and exc.status_code == 404:
                results.put(
                    (
                        None,
                        "No original recording is available "
                        "for this activity.",
                    )
                )
                return
            results.put(
                (
                    None,
                    f"Garmin returned HTTP {exc.status_code}. "
                    "Check access and try again.",
                )
            )
        except requests.RequestException:
            results.put(
                (
                    None,
                    "Network request failed. "
                    "Check your connection and try again.",
                )
            )
        except (GarminPersonalApiError, OSError, ValueError):
            results.put(
                (
                    None,
                    "Could not load Garmin data. "
                    "Check the API key and try again.",
                )
            )
        except Exception:
            results.put(
                (
                    None,
                    "Could not load Garmin data due to an unexpected error.",
                )
            )

    def set_busy(busy: bool) -> None:
        for control in (
            button,
            vo2_chart.year,
            activity_chart.heading.selector,
            sleep_charts.heading.selector,
            *activity_controls,
            *sleep_controls,
            *mileage_controls,
        ):
            control.state(["disabled" if busy else "!disabled"])
        update_detail_button()

    def selected_activity() -> ActivityRef | None:
        selection = activity_table.selection()
        return activity_refs.get(selection[0]) if selection else None

    def update_detail_button() -> None:
        enabled = selected_activity() is not None and not button.instate(
            ["disabled"]
        )
        detail_button.state(["!disabled" if enabled else "disabled"])

    def close_detail() -> None:
        detail_chart.grid_remove()
        activities.rowconfigure(4, weight=0, minsize=0)

    def selection_changed(_event: tk.Event) -> None:
        close_detail()
        update_detail_button()

    def show_activities(history: _ActivityHistory) -> None:
        nonlocal activity_refs
        close_detail()
        activity_refs = history.references
        activity_view.load(
            history.rows, history.period, row_ids=tuple(activity_refs)
        )
        update_detail_button()

    def show_sleep(report: _SleepReport) -> None:
        sleep_view.load(report.rows, (report.rows[-1][0], report.rows[0][0]))
        sleep_charts.load(
            report.chart_period,
            report.nights,
            report.heart_rates,
            heart_rate_period=report.heart_rate_period,
        )

    def show_mileage(
        report: _MileageReport, *, reveal_custom: bool = False
    ) -> None:
        nonlocal mileage_report
        mileage_report = report
        for sport, chart in mileage_charts.items():
            chart.load(report.weekly_series[sport])
        activity_chart.load(report.activity_weeks)
        sections = report.defaults + [
            ("Custom", totals) for totals in report.custom
        ]
        mileage_table.delete(*mileage_table.get_children())
        for label, totals in sections:
            start, end = totals.period
            mileage_table.insert(
                "",
                "end",
                values=(label, "", "", "", f"{start} to {end}"),
                tags=("period",),
            )
            for row in totals.rows:
                mileage_table.insert("", "end", values=row)
        mileage_table.yview_moveto(1 if reveal_custom and report.custom else 0)

    def poll(
        selection: DateRange | None, steps_refreshed: bool = False
    ) -> None:
        nonlocal mileage_report
        try:
            data, detail = results.get_nowait()
        except queue.Empty:
            root.after(100, poll, selection, steps_refreshed)
            return
        if isinstance(data, _StepUpdate):
            values[TODAYS_STEPS].set(data.value)
            message.set("Today's steps refreshed. Updating other Garmin data…")
            root.after_idle(poll, selection, True)
            return
        progress.stop()
        set_busy(False)
        if data is None:
            vo2_chart.year.set(str(vo2_chart.loaded_year))
            for heading in (activity_chart.heading, sleep_charts.heading):
                heading.selector.set(heading.loaded_window)
            if steps_refreshed:
                message.set(
                    detail
                    + " Today's steps were updated. Other values are retained."
                )
            else:
                message.set(detail + " Previous values are retained.")
            return
        if isinstance(data, _DashboardSnapshot):
            for name, value in data.summary.items():
                values[name].set(value)
            vo2_indicator.load(data.vo2_max)
            vo2_chart.load(data.vo2_history)
            sleep_indicator.load(data.sleep_percentages)
            activity_indicator.load(
                data.weekly_activity_percentages,
                has_duration=data.weekly_activity_seconds != 0,
            )
            show_activities(data.activities)
            show_sleep(data.sleep)
            show_mileage(data.mileage)
            status.set(f"Last successful update: {detail}")
            message.set("Update complete.")
        elif isinstance(data, Vo2History):
            vo2_chart.load(data)
            message.set("VO₂ max history loaded.")
        elif isinstance(data, tuple):
            if mileage_report is not None:
                mileage_report = replace(mileage_report, activity_weeks=data)
            activity_chart.load(data)
            message.set("Weekly activity duration loaded.")
        elif isinstance(data, _MileageReport):
            activity_chart.heading.select_date_range(
                has_custom=bool(data.custom)
            )
            show_mileage(data, reveal_custom=True)
            message.set("Mileage loaded.")
        elif isinstance(data, _ActivityHistory):
            show_activities(data)
            active_ranges["activities"] = selection
            message.set("Activities loaded.")
        elif isinstance(data, ActivityDetail):
            if data.activity != selected_activity():
                message.set(
                    "Selection changed. "
                    "Select Load details for the new activity."
                )
                return
            activities.rowconfigure(4, weight=3, minsize=120)
            detail_chart.grid(
                row=4, column=0, columnspan=2, sticky="nsew", pady=(6, 0)
            )
            detail_chart.load(data)
            message.set(
                "Activity loaded. "
                "Click or drag on the chart to inspect a time."
            )
        elif isinstance(data, _SleepChartData):
            sleep_charts.load_sleep(data.period, data.nights)
            message.set("Sleep history loaded.")
        else:
            sleep_charts.heading.select_date_range(
                has_custom=selection is not None
            )
            show_sleep(data)
            active_ranges["sleep"] = selection
            message.set("Sleep loaded.")

    def begin_load(
        target: LoadTarget, selection: DateRange | None = None
    ) -> None:
        activity = selected_activity() if target == "detail" else None
        if target == "detail" and activity is None:
            return
        ranges = active_ranges.copy()
        if target in ("activities", "sleep"):
            ranges[target] = selection
        set_busy(True)
        message.set(
            {
                "all": "Updating Garmin data…",
                "activities": "Loading activities…",
                "detail": "Loading activity details…",
                "sleep": "Loading sleep…",
                "sleep_chart": "Loading sleep history…",
                "mileage": "Loading mileage…",
                "mileage_chart": "Loading weekly activity duration…",
                "vo2": "Loading VO₂ max history…",
            }[target]
        )
        progress.start()
        threading.Thread(
            target=worker,
            args=(
                target,
                ranges,
                selection,
                mileage_report,
                int(vo2_chart.year.get()),
                activity_chart.heading.selected_window,
                sleep_charts.heading.selected_window,
                activity,
            ),
            daemon=True,
        ).start()
        root.after(100, poll, selection)

    button = ttk.Button(
        actions, text="Update", command=lambda: begin_load("all")
    )
    button.pack(side="left")
    progress.pack(side="left", padx=12)
    ttk.Label(frame, textvariable=status).pack(anchor="w", pady=(12, 0))
    ttk.Label(frame, textvariable=message, wraplength=640).pack(
        anchor="w", pady=(4, 12)
    )
    tabs = ttk.Notebook(frame)
    tabs.pack(fill="both", expand=True)
    tabs.enable_traversal()
    summary = ttk.Frame(tabs, padding=8)
    tabs.add(summary, text="Summary")
    vo2_indicator, sleep_indicator, activity_indicator, vo2_chart = (
        _show_summary_fields(summary, values)
    )
    vo2_chart.year.bind("<<ComboboxSelected>>", lambda _: begin_load("vo2"))

    activities = ttk.Frame(tabs, padding=8)
    tabs.add(activities, text="Activities")
    activity_controls = _date_controls(
        activities,
        lambda selection: begin_load("activities", selection),
        message.set,
    )
    activity_bar = ttk.Frame(activities)
    activity_bar.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0, 6))
    activity_status = ttk.Label(activity_bar)
    activity_status.pack(side="left")
    detail_button = ttk.Button(
        activity_bar,
        text="Load details",
        command=lambda: begin_load("detail"),
        state="disabled",
    )
    detail_button.pack(side="right")
    activity_table = _tab_table(
        activities,
        (
            ("start", "Local start", "w"),
            ("name", "Name", "w"),
            ("duration", "Duration", "e"),
            ("distance", "Dist. (km)", "e"),
            ("heart_rate", "HR (bpm)", "e"),
            ("calories", "Calories (kcal)", "e"),
            ("pace", "Pace (min/km)", "e"),
            ("speed", "Speed (km/h)", "e"),
        ),
        row=2,
    )
    activity_table.configure(height=4)
    activity_table.bind("<<TreeviewSelect>>", selection_changed)
    detail_chart = ActivityChart(activities, close_detail)
    activity_view = TableView(
        activity_table,
        activity_status,
        {
            "duration": "duration",
            "distance": "number",
            "heart_rate": "number_pair",
            "calories": "number",
            "pace": "duration_pair",
            "speed": "number_pair",
        },
        samples={"start": "8888-88-88 88:88", "name": "Activity name"},
        fit_to_data=("start", "name"),
    )

    sleep = ttk.Frame(tabs, padding=8)
    tabs.add(sleep, text="Sleep")
    sleep_controls = _date_controls(
        sleep, lambda selection: begin_load("sleep", selection), message.set
    )
    sleep_charts = SleepCharts(sleep)
    sleep_charts.heading.selector.bind(
        "<<ComboboxSelected>>", lambda _: begin_load("sleep_chart")
    )
    sleep_charts.grid(
        row=1, column=0, columnspan=2, sticky="nsew", pady=(2, 8)
    )
    sleep.rowconfigure(1, weight=3, minsize=120)
    sleep_status = ttk.Label(sleep)
    sleep_status.grid(row=2, column=0, sticky="w", pady=(0, 6))
    sleep_table = _tab_table(
        sleep,
        (
            ("date", "Sleep date", "w"),
            ("start", "Start time", "w"),
            ("end", "End time", "w"),
            ("total", "Duration", "e"),
            ("deep", "Deep sleep", "e"),
            ("light", "Light sleep", "e"),
            ("rem", "REM", "e"),
            ("awake", "Awake", "e"),
            ("resting_hr", "Resting HR (bpm)", "e"),
        ),
        row=3,
    )
    sleep_table.configure(height=4)
    sleep_view = TableView(
        sleep_table,
        sleep_status,
        {
            "total": "duration",
            "deep": "duration",
            "light": "duration",
            "rem": "duration",
            "awake": "duration",
            "resting_hr": "number",
        },
        samples={
            "date": "8888-88-88",
            "start": "8888-88-88 88:88",
            "end": "8888-88-88 88:88",
        },
        fit_to_data=("date", "start", "end"),
    )

    mileage = ttk.Frame(tabs, padding=8)
    tabs.add(mileage, text="Mileage")
    mileage_controls = _date_controls(
        mileage,
        lambda selection: begin_load("mileage", selection),
        message.set,
    )
    charts = ttk.Frame(mileage)
    charts.grid(row=1, column=0, columnspan=2, sticky="nsew", pady=(1, 8))
    mileage.rowconfigure(1, weight=2)
    charts.rowconfigure(0, weight=1, minsize=92)
    charts.rowconfigure(1, weight=1, minsize=96)
    mileage_charts = {}
    for column, sport in enumerate(_CHART_SPORTS):
        charts.columnconfigure(column, weight=1, uniform="mileage_charts")
        chart = WeeklyMileageChart(charts, sport)
        padx = (
            6 if column > 0 else 0,
            6 if column < len(_CHART_SPORTS) - 1 else 0,
        )
        chart.grid(row=0, column=column, sticky="nsew", padx=padx)
        mileage_charts[sport] = chart
    activity_chart = WeeklyActivityChart(charts)
    activity_chart.heading.selector.bind(
        "<<ComboboxSelected>>", lambda _: begin_load("mileage_chart")
    )
    activity_chart.grid(
        row=1,
        column=0,
        columnspan=len(_CHART_SPORTS),
        sticky="nsew",
        pady=(8, 0),
    )
    period_font = font.Font(root=mileage, font="TkHeadingFont")
    period_font.configure(weight="bold")
    mileage_table = _tab_table(
        mileage,
        (
            ("sport", "Activity type", "w"),
            ("count", "Count", "e"),
            ("duration", "Duration (HH:mm)", "e"),
            ("distance", "Distance (km)", "e"),
            ("calories", "Calories burned (kcal)", "e"),
        ),
        row=2,
        min_column_width=period_font.measure("0000-00-00 to 0000-00-00") + 16,
    )
    mileage_table.tag_configure(
        "period", font=period_font, background="#dceafa", foreground="#153555"
    )
    mileage_table.configure(height=4)
    _size_dashboard_window(root)
    root.deiconify()
    root.mainloop()
