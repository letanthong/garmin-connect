"""Read and display a small, local Garmin dashboard."""

from __future__ import annotations

import math
import queue
import threading
import tkinter as tk
from argparse import ArgumentTypeError
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from tkinter import font, ttk
from typing import Any, Literal

import requests
from garmin_personal_api import GarminPersonalApiError, HttpError

from .cli import authenticated_client, discover_key, iso_date
from .date_picker import open_calendar
from .export import iter_activities

UNAVAILABLE = "Not available"
WEEKLY_TOTALS = "Weekly totals"
_ACTIVITY_NA = "NA"
_PACE_ACTIVITY_TYPES = frozenset({"running", "treadmill_running", "walking", "trail_running"})
_CYCLING_ACTIVITY_TYPES = frozenset({"cycling", "indoor_cycling"})
_SLEEP_FIELDS = (
    "sleepTimeSeconds",
    "deepSleepSeconds",
    "lightSleepSeconds",
    "remSleepSeconds",
    "awakeSleepSeconds",
)
_SLEEP_SUMMARY_DAYS = 31

type ActivityRow = tuple[str, ...]
type DateRange = tuple[str, str]
type MileageRow = tuple[str, str, str, str, str]
type SleepRow = tuple[str, ...]
type LoadTarget = Literal["all", "activities", "sleep", "mileage"]


@dataclass(frozen=True)
class _ActivityHistory:
    period: DateRange
    rows: list[ActivityRow]


@dataclass(frozen=True)
class _MileageTotals:
    period: DateRange
    rows: list[MileageRow]


@dataclass(frozen=True)
class _DashboardSnapshot:
    summary: dict[str, str]
    activities: _ActivityHistory
    sleep_history: list[SleepRow]
    mileage: _MileageTotals


def _parse_timestamp(value: str) -> datetime | None:
    if len(value) > len("YYYY-MM-DD"):
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            pass
    return None


def _format_timestamp(
    value: datetime | str | None, *, timespec: Literal["minutes", "seconds"] = "seconds"
) -> str:
    if isinstance(value, str):
        value = _parse_timestamp(value)
    if isinstance(value, datetime):
        return value.replace(tzinfo=None).isoformat(sep=" ", timespec=timespec)
    return UNAVAILABLE


def _sleep_timestamp(record: dict[str, Any], boundary: str) -> str:
    for zone in ("Local", "GMT"):
        value = record.get(f"sleep{boundary}Timestamp{zone}")
        try:
            if type(value) is int or (isinstance(value, str) and value.isdecimal()):
                milliseconds = int(value)
                if milliseconds <= 0:
                    continue
                # Garmin's Local milliseconds already encode the recorded wall-clock time.
                timestamp = datetime.fromtimestamp(milliseconds // 1000, UTC)
            else:
                timestamp = _parse_timestamp(value) if isinstance(value, str) else None
            if timestamp is None:
                continue
            if zone == "GMT":
                if timestamp.tzinfo is None:
                    timestamp = timestamp.replace(tzinfo=UTC)
                timestamp = timestamp.astimezone()
        except (ValueError, OverflowError, OSError):
            continue
        return _format_timestamp(timestamp, timespec="minutes")
    return UNAVAILABLE


def _activity_type(activity: dict[str, Any]) -> str:
    value = activity.get("activityType")
    if isinstance(value, dict):
        value = value.get("typeKey")
    return str(value) if value else _ACTIVITY_NA


def _measurement(value: Any) -> int | float | None:
    if type(value) in (int, float) and math.isfinite(value) and value >= 0:
        return value
    return None


def _vo2_rating(value: int | float) -> str:
    for upper_limit, rating in (
        (40.5, "Poor"),
        (44, "Fair"),
        (48.3, "Good"),
        (54, "Excellent"),
    ):
        if value < upper_limit:
            return rating
    return "Superior"


def _format_duration(seconds: int | float | None) -> str:
    return str(timedelta(seconds=int(seconds))) if seconds is not None else UNAVAILABLE


def _activity_summary(activity: dict[str, Any]) -> str:
    name = activity.get("activityName") or UNAVAILABLE
    start = _format_timestamp(activity.get("startTimeLocal"))
    distance = _measurement(activity.get("distance"))
    distance_text = f"{distance / 1000:.2f} km" if distance is not None else UNAVAILABLE
    duration = _format_duration(_measurement(activity.get("duration")))
    heart_rate = _measurement(activity.get("averageHR"))
    calories = _measurement(activity.get("calories"))
    calories_text = f"{calories:g} kcal" if calories is not None else UNAVAILABLE

    metrics = [f"Distance: {distance_text}", f"Duration: {duration}"]
    if heart_rate:
        metrics.append(f"Avg. heart rate: {heart_rate:g} bpm")
    metrics.append(f"Calories: {calories_text}")
    return f"{name} | {start}\n{' | '.join(metrics)}"


def _format_minute_duration(seconds: int | float | None, *, unavailable: str = UNAVAILABLE) -> str:
    if seconds is None:
        return unavailable
    hours, minutes = divmod(int(seconds) // 60, 60)
    return f"{hours:02d}:{minutes:02d}"


def _sleep_durations(record: dict[str, Any]) -> tuple[str, ...]:
    return tuple(
        _format_minute_duration(_measurement(record.get(field))) for field in _SLEEP_FIELDS
    )


def _sleep_summary(records: list[Any]) -> str:
    sleep = max(
        (
            record
            for record in records
            if isinstance(record, dict)
            and isinstance(record.get("calendarDate"), str)
            and record["calendarDate"]
            and any(_measurement(record.get(field)) is not None for field in _SLEEP_FIELDS)
        ),
        key=lambda record: record["calendarDate"],
        default=None,
    )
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


def _resting_heart_rate(client: Any, day: date) -> str:
    try:
        data = client.get_daily_heart_rate(day)
    except HttpError as exc:
        if exc.status_code == 404:
            return UNAVAILABLE
        raise
    if data is None:
        return UNAVAILABLE
    if not isinstance(data, dict):
        raise ValueError("Unexpected daily heart rate data from Garmin")
    value = _measurement(data.get("restingHeartRate"))
    return f"{value:g}" if value else UNAVAILABLE


def _sleep_history(client: Any, records: list[Any], start: date, end: date) -> list[SleepRow]:
    by_date: dict[str, dict[str, Any]] = {}
    for record in records:
        if isinstance(record, dict) and isinstance(record.get("calendarDate"), str):
            by_date.setdefault(record["calendarDate"], record)

    rows = []
    for offset in range((end - start).days + 1):
        day = end - timedelta(days=offset)
        date_text = day.isoformat()
        record = by_date.get(date_text, {})
        rows.append(
            (
                date_text,
                _sleep_timestamp(record, "Start"),
                _sleep_timestamp(record, "End"),
                *_sleep_durations(record),
                _resting_heart_rate(client, day),
            )
        )
    return rows


def _format_pace(speed: int | float | None) -> str:
    if not speed:
        return _ACTIVITY_NA
    seconds_per_km = 1000 / speed
    if not 0 < seconds_per_km < math.inf:
        return _ACTIVITY_NA
    minutes, seconds = divmod(round(seconds_per_km), 60)
    return f"{minutes:02d}:{seconds:02d}"


def _format_speed(speed: int | float | None) -> str:
    return f"{speed * 3.6:.2f}" if speed is not None else _ACTIVITY_NA


def _activity_row(activity: dict[str, Any]) -> ActivityRow:
    start = _format_timestamp(activity.get("startTimeLocal"), timespec="minutes")
    activity_type = _activity_type(activity)
    duration = _measurement(activity.get("duration"))
    distance = _measurement(activity.get("distance"))
    average_hr = _measurement(activity.get("averageHR"))
    max_hr = _measurement(activity.get("maxHR"))
    heart_rate = "/".join(f"{rate:g}" if rate else _ACTIVITY_NA for rate in (average_hr, max_hr))
    calories = _measurement(activity.get("calories"))
    average_speed = _measurement(activity.get("averageSpeed"))
    if not average_speed and distance and duration:
        average_speed = _measurement(distance / duration)
    max_speed = _measurement(activity.get("maxSpeed"))
    pace_pair = speed_pair = f"{_ACTIVITY_NA}/{_ACTIVITY_NA}"
    if activity_type in _PACE_ACTIVITY_TYPES:
        pace_pair = f"{_format_pace(average_speed)}/{_format_pace(max_speed)}"
    else:
        average = (
            _format_speed(average_speed)
            if activity_type in _CYCLING_ACTIVITY_TYPES
            else _ACTIVITY_NA
        )
        speed_pair = f"{average}/{_format_speed(max_speed)}"
    return (
        start if start != UNAVAILABLE else _ACTIVITY_NA,
        str(activity.get("activityName") or _ACTIVITY_NA),
        activity_type,
        _format_minute_duration(duration, unavailable=_ACTIVITY_NA),
        f"{distance / 1000:.2f}" if distance is not None else _ACTIVITY_NA,
        heart_rate,
        f"{calories:g}" if calories is not None else _ACTIVITY_NA,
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


def _fetch_activity_history(
    client: Any, today: date, activity_range: DateRange | None
) -> _ActivityHistory:
    period = activity_range or _calendar_week(today)
    start, end = period
    activities = iter_activities(client, start_date=start, end_date=end)
    return _ActivityHistory(period, [_activity_row(activity) for activity in activities])


def _fetch_mileage(client: Any, period: DateRange) -> _MileageTotals:
    start, end = period
    rows: list[MileageRow] = []
    for label, filters in (
        ("Running", {"activity_type": "running"}),
        ("Cycling", {"activity_type": "cycling"}),
        ("Weight training", {"activity_subtype": "strength_training"}),
    ):
        totals: dict[str, int | float | None] = dict.fromkeys(
            ("distance", "duration", "calories"), 0
        )
        count = 0
        for activity in iter_activities(client, start_date=start, end_date=end, **filters):
            if activity.get("isParent") is True:
                continue
            count += 1
            for field, subtotal in totals.items():
                value = _measurement(activity.get(field))
                totals[field] = (
                    subtotal + value if subtotal is not None and value is not None else None
                )

        distance = totals["distance"]
        distance_text = (
            f"{distance / 1000:.2f} km ({distance / 1609.344:.2f} mi)"
            if distance is not None
            else UNAVAILABLE
        )
        duration_text = _format_minute_duration(totals["duration"])
        calories = totals["calories"]
        calories_text = f"{calories:g}" if calories is not None else UNAVAILABLE
        rows.append((label, str(count), duration_text, distance_text, calories_text))
    return _MileageTotals(period, rows)


def _weekly_totals_text(mileage: _MileageTotals) -> str:
    start, end = mileage.period
    lines = [f"{start} to {end}"]
    for label, _, duration, distance, calories in mileage.rows:
        distance_text = f"Distance: {UNAVAILABLE}" if distance == UNAVAILABLE else distance
        calories_text = (
            f"Calories: {UNAVAILABLE}" if calories == UNAVAILABLE else f"{calories} kcal"
        )
        lines.append(f"{label}: {distance_text} | Duration: {duration} | {calories_text}")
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


def _sleep_bounds(today: date, sleep_range: DateRange | None) -> tuple[date, date]:
    start, end = sleep_range or _calendar_week(today)
    return date.fromisoformat(start), date.fromisoformat(end)


def _fetch_sleep_rows(client: Any, today: date, sleep_range: DateRange | None) -> list[SleepRow]:
    start, end = _sleep_bounds(today, sleep_range)
    return _sleep_history(client, _fetch_sleep_summaries(client, start, end), start, end)


def _fetch_summary(
    client: Any, now: datetime, sleep_data: list[Any], history: Iterable[dict[str, Any]]
) -> tuple[dict[str, str], _MileageTotals]:
    today = now.date()
    date_text = today.isoformat()
    steps_data = client.get_daily_steps(today, today)
    if not isinstance(steps_data, list):
        raise ValueError("Unexpected wellness data from Garmin")
    steps = next(
        (
            x.get("totalSteps")
            for x in steps_data
            if isinstance(x, dict) and x.get("calendarDate") == date_text
        ),
        None,
    )
    latest = None
    vo2_text = UNAVAILABLE
    for activity in history:
        if latest is None:
            latest = activity
        vo2 = _measurement(activity.get("vO2MaxValue"))
        if vo2 is not None:
            vo2_text = f"{vo2} | {_vo2_rating(vo2)}"
            break

    weekly_mileage = _fetch_mileage(client, _calendar_week(today))
    summary = {
        "VO₂ max": vo2_text,
        "Today's steps": str(steps) if steps is not None else UNAVAILABLE,
        "Sleep": _sleep_summary(sleep_data),
        "Latest activity": _activity_summary(latest) if latest is not None else UNAVAILABLE,
        WEEKLY_TOTALS: _weekly_totals_text(weekly_mileage),
    }
    return summary, weekly_mileage


def fetch_dashboard(client: Any, now: datetime) -> dict[str, str]:
    """Build the dashboard summary for the current local date."""
    today = now.date()
    summary, _ = _fetch_summary(
        client,
        now,
        _fetch_sleep_summaries(client, today - timedelta(days=_SLEEP_SUMMARY_DAYS - 1), today),
        iter_activities(client),
    )
    return summary


def _fetch_snapshot(
    client: Any,
    now: datetime,
    activity_range: DateRange | None = None,
    sleep_range: DateRange | None = None,
    mileage_range: DateRange | None = None,
) -> _DashboardSnapshot:
    today = now.date()
    summary_start = today - timedelta(days=_SLEEP_SUMMARY_DAYS - 1)
    sleep_data = _fetch_sleep_summaries(client, summary_start, today)
    activities = _fetch_activity_history(client, today, activity_range)
    start, end = _sleep_bounds(today, sleep_range)
    history_sleep_data = (
        sleep_data
        if summary_start <= start and end <= today
        else _fetch_sleep_summaries(client, start, end)
    )
    summary, weekly_mileage = _fetch_summary(client, now, sleep_data, iter_activities(client))
    mileage = (
        _fetch_mileage(client, mileage_range)
        if mileage_range is not None and mileage_range != weekly_mileage.period
        else weekly_mileage
    )
    return _DashboardSnapshot(
        summary=summary,
        activities=activities,
        sleep_history=_sleep_history(client, history_sleep_data, start, end),
        mileage=mileage,
    )


def _tab_table(
    parent: ttk.Frame,
    columns: tuple[tuple[str, str, str], ...],
    *,
    row: int = 0,
) -> ttk.Treeview:
    parent.columnconfigure(0, weight=1)
    parent.rowconfigure(row, weight=1)
    keys = [key for key, _, _ in columns]
    table = ttk.Treeview(parent, columns=keys, show="headings", selectmode="browse")
    heading_font = font.Font(
        root=parent, font=ttk.Style(parent).lookup("Treeview.Heading", "font") or "TkHeadingFont"
    )
    minimum_width = max(120, max(heading_font.measure(title) for _, title, _ in columns) + 16)
    for key, title, anchor in columns:
        table.heading(key, text=title, anchor=anchor)
        table.column(key, width=minimum_width, minwidth=minimum_width, anchor=anchor, stretch=True)

    def balance_widths() -> None:
        # Preserve the width Tk allocated to the table and redistribute its rounding remainder.
        current = [table.column(key, "width") for key in keys]
        width, remainder = divmod(sum(current), len(keys))
        for index, key in enumerate(keys):
            target = width + (index < remainder)
            if target != current[index]:
                table.column(key, width=target)

    table.bind("<Configure>", lambda _event: table.after_idle(balance_widths), add="+")
    vertical = ttk.Scrollbar(parent, orient="vertical", command=table.yview)
    horizontal = ttk.Scrollbar(parent, orient="horizontal", command=table.xview)
    table.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
    table.grid(row=row, column=0, sticky="nsew")
    vertical.grid(row=row, column=1, sticky="ns")
    horizontal.grid(row=row + 1, column=0, sticky="ew")
    return table


def _replace_rows(table: ttk.Treeview, rows: Iterable[tuple[str, ...]]) -> None:
    table.delete(*table.get_children())
    for row in rows:
        table.insert("", "end", values=row)
    table.yview_moveto(0)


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

        calendar_button = ttk.Button(fields, text="Calendar", width=8, command=pick)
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
    ttk.Label(fields, text="YYYY-MM-DD").pack(side="left", padx=(8, 0))
    return start_entry, start_calendar, end_entry, end_calendar, button


def run_dashboard(key_file: Path | None, timeout: float, refresh_token: bool) -> None:
    root = tk.Tk()
    root.title("Garmin dashboard")
    root.minsize(680, 410)
    frame = ttk.Frame(root, padding=18)
    frame.pack(fill="both", expand=True)
    actions = ttk.Frame(frame)
    actions.pack(fill="x")
    status = tk.StringVar(value="Last successful refresh: Never")
    message = tk.StringVar(value="Select Refresh data to load your Garmin data.")
    activity_status = tk.StringVar()
    sleep_status = tk.StringVar()
    mileage_status = tk.StringVar()
    active_ranges: dict[str, DateRange | None] = {
        "activities": None,
        "sleep": None,
        "mileage": None,
    }
    values = {
        name: tk.StringVar(value=UNAVAILABLE)
        for name in ("VO₂ max", "Today's steps", "Sleep", "Latest activity", WEEKLY_TOTALS)
    }
    results: queue.Queue[
        tuple[_DashboardSnapshot | _ActivityHistory | _MileageTotals | list[SleepRow] | None, str]
    ] = queue.Queue()
    progress = ttk.Progressbar(actions, mode="indeterminate", length=110)

    def worker(target: LoadTarget, ranges: dict[str, DateRange | None]) -> None:
        try:
            key = discover_key(key_file)
            with authenticated_client(key, timeout, refresh_token) as client:
                now = datetime.now().astimezone()
                if target == "activities":
                    data = _fetch_activity_history(client, now.date(), ranges["activities"])
                elif target == "sleep":
                    data = _fetch_sleep_rows(client, now.date(), ranges["sleep"])
                elif target == "mileage":
                    data = _fetch_mileage(client, ranges["mileage"] or _calendar_week(now.date()))
                else:
                    data = _fetch_snapshot(
                        client, now, ranges["activities"], ranges["sleep"], ranges["mileage"]
                    )
            stamp = _format_timestamp(datetime.now().astimezone())
            results.put((data, stamp))
        except HttpError as exc:
            results.put(
                (None, f"Garmin returned HTTP {exc.status_code}. Check access and try again.")
            )
        except requests.RequestException:
            results.put((None, "Network request failed. Check your connection and try again."))
        except (GarminPersonalApiError, OSError, ValueError):
            results.put((None, "Could not load Garmin data. Check the API key and try again."))
        except Exception:
            results.put((None, "Could not load Garmin data due to an unexpected error."))

    def set_busy(busy: bool) -> None:
        for control in (button, *activity_controls, *sleep_controls, *mileage_controls):
            control.state(["disabled" if busy else "!disabled"])

    def show_activity_history(history: _ActivityHistory) -> None:
        _replace_rows(activity_table, history.rows)
        start, end = history.period
        label = (
            f"Activities shown: {len(history.rows)}" if history.rows else "No activities recorded"
        )
        activity_status.set(f"{label} ({start} to {end})")

    def show_sleep_rows(rows: list[SleepRow]) -> None:
        _replace_rows(sleep_table, rows)
        start, end = rows[-1][0], rows[0][0]
        sleep_status.set(f"Sleep dates shown: {len(rows)} ({start} to {end})")

    def show_mileage(totals: _MileageTotals) -> None:
        _replace_rows(mileage_table, totals.rows)
        start, end = totals.period
        mileage_status.set(f"{start} to {end}")

    def poll(selection: DateRange | None) -> None:
        try:
            data, detail = results.get_nowait()
        except queue.Empty:
            root.after(100, poll, selection)
            return
        progress.stop()
        set_busy(False)
        if data is None:
            message.set(detail + " Previous values are retained.")
            return
        if isinstance(data, _DashboardSnapshot):
            for name, value in data.summary.items():
                values[name].set(value)
            show_activity_history(data.activities)
            show_sleep_rows(data.sleep_history)
            show_mileage(data.mileage)
            status.set(f"Last successful refresh: {detail}")
            message.set("Refresh complete.")
        elif isinstance(data, _MileageTotals):
            show_mileage(data)
            active_ranges["mileage"] = selection
            message.set("Mileage loaded.")
        elif isinstance(data, _ActivityHistory):
            show_activity_history(data)
            active_ranges["activities"] = selection
            message.set("Activities loaded.")
        else:
            show_sleep_rows(data)
            active_ranges["sleep"] = selection
            message.set("Sleep loaded.")

    def begin_load(target: LoadTarget, selection: DateRange | None = None) -> None:
        ranges = active_ranges.copy()
        if target != "all":
            ranges[target] = selection
        set_busy(True)
        message.set(
            {
                "all": "Refreshing Garmin data…",
                "activities": "Loading activities…",
                "sleep": "Loading sleep…",
                "mileage": "Loading mileage…",
            }[target]
        )
        progress.start()
        threading.Thread(target=worker, args=(target, ranges), daemon=True).start()
        root.after(100, poll, selection)

    button = ttk.Button(actions, text="Refresh data", command=lambda: begin_load("all"))
    button.pack(side="left")
    progress.pack(side="left", padx=12)
    ttk.Label(frame, textvariable=status).pack(anchor="w", pady=(12, 0))
    ttk.Label(frame, textvariable=message, wraplength=640).pack(anchor="w", pady=(4, 12))
    tabs = ttk.Notebook(frame)
    tabs.pack(fill="both", expand=True)
    tabs.enable_traversal()
    summary = ttk.Frame(tabs, padding=8)
    tabs.add(summary, text="Summary")
    summary.columnconfigure(1, weight=1)
    for row, (name, value) in enumerate(values.items()):
        ttk.Label(summary, text=name + ":").grid(
            row=row, column=0, sticky="nw", padx=(0, 16), pady=5
        )
        ttk.Label(summary, textvariable=value, wraplength=470, justify="left").grid(
            row=row, column=1, sticky="nw", pady=5
        )

    activities = ttk.Frame(tabs, padding=8)
    tabs.add(activities, text="Activities")
    activity_controls = _date_controls(
        activities,
        lambda selection: begin_load("activities", selection),
        message.set,
    )
    ttk.Label(activities, textvariable=activity_status).grid(
        row=1, column=0, sticky="w", pady=(0, 6)
    )
    activity_table = _tab_table(
        activities,
        (
            ("start", "Local start", "w"),
            ("name", "Name", "w"),
            ("type", "Type", "w"),
            ("duration", "Duration", "e"),
            ("distance", "Distance (km)", "e"),
            ("heart_rate", "Avg./max HR (bpm)", "e"),
            ("calories", "Calories (kcal)", "e"),
            ("pace", "Avg./max pace (min/km)", "e"),
            ("speed", "Avg./max speed (km/h)", "e"),
        ),
        row=2,
    )

    sleep = ttk.Frame(tabs, padding=8)
    tabs.add(sleep, text="Sleep")
    sleep_controls = _date_controls(
        sleep, lambda selection: begin_load("sleep", selection), message.set
    )
    ttk.Label(sleep, textvariable=sleep_status).grid(row=1, column=0, sticky="w", pady=(0, 6))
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
            ("resting_hr", "Resting heart rate (bpm)", "e"),
        ),
        row=2,
    )

    mileage = ttk.Frame(tabs, padding=8)
    tabs.add(mileage, text="Mileage")
    mileage_controls = _date_controls(
        mileage, lambda selection: begin_load("mileage", selection), message.set
    )
    ttk.Label(mileage, textvariable=mileage_status).grid(row=1, column=0, sticky="w", pady=(0, 6))
    mileage_table = _tab_table(
        mileage,
        (
            ("sport", "Activity type", "w"),
            ("count", "Count", "e"),
            ("duration", "Duration (HH:mm)", "e"),
            ("distance", "Distance", "e"),
            ("calories", "Calories (kcal)", "e"),
        ),
        row=2,
    )
    root.mainloop()
