"""Read and display a small, local Garmin dashboard."""

from __future__ import annotations

import math
import queue
import threading
import tkinter as tk
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from itertools import chain, islice
from pathlib import Path
from tkinter import ttk
from typing import Any, Literal

import requests
from garmin_personal_api import GarminPersonalApiError, HttpError

from .cli import authenticated_client, discover_key
from .export import iter_activities

UNAVAILABLE = "Not available"
WEEKLY_MILEAGE = "Weekly mileage"
_ACTIVITY_NA = "NA"
_ACTIVITY_HISTORY_LIMIT = 30
_SLEEP_FIELDS = (
    "sleepTimeSeconds",
    "deepSleepSeconds",
    "lightSleepSeconds",
    "remSleepSeconds",
    "awakeSleepSeconds",
)
_SLEEP_HISTORY_DAYS = 15

type ActivityRow = tuple[str, ...]
type SleepRow = tuple[str, ...]


@dataclass(frozen=True)
class _DashboardSnapshot:
    summary: dict[str, str]
    activities: list[ActivityRow]
    sleep_history: list[SleepRow]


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


def _sleep_history(records: list[Any], today: date) -> list[SleepRow]:
    by_date: dict[str, dict[str, Any]] = {}
    for record in records:
        if isinstance(record, dict) and isinstance(record.get("calendarDate"), str):
            by_date.setdefault(record["calendarDate"], record)

    rows = []
    for offset in range(_SLEEP_HISTORY_DAYS):
        day = (today - timedelta(days=offset)).isoformat()
        record = by_date.get(day, {})
        rows.append(
            (
                day,
                _sleep_timestamp(record, "Start"),
                _sleep_timestamp(record, "End"),
                *_sleep_durations(record),
            )
        )
    return rows


def _activity_row(activity: dict[str, Any]) -> ActivityRow:
    start = _format_timestamp(activity.get("startTimeLocal"), timespec="minutes")
    duration = _measurement(activity.get("duration"))
    distance = _measurement(activity.get("distance"))
    average_hr = _measurement(activity.get("averageHR"))
    max_hr = _measurement(activity.get("maxHR"))
    calories = _measurement(activity.get("calories"))
    max_speed = _measurement(activity.get("maxSpeed"))
    return (
        start if start != UNAVAILABLE else _ACTIVITY_NA,
        str(activity.get("activityName") or _ACTIVITY_NA),
        _activity_type(activity),
        _format_minute_duration(duration, unavailable=_ACTIVITY_NA),
        f"{distance / 1000:.2f}" if distance is not None else _ACTIVITY_NA,
        f"{average_hr:g}" if average_hr else _ACTIVITY_NA,
        f"{max_hr:g}" if max_hr else _ACTIVITY_NA,
        f"{calories:g}" if calories is not None else _ACTIVITY_NA,
        f"{max_speed * 3.6:.2f}" if max_speed is not None else _ACTIVITY_NA,
    )


def _weekly_mileage(client: Any, today: date) -> str:
    monday = today - timedelta(days=today.weekday())
    period = f"{monday.isoformat()} to {today.isoformat()}"
    meters = 0.0
    for activity in iter_activities(
        client,
        start_date=monday.isoformat(),
        end_date=today.isoformat(),
        activity_type="running",
    ):
        distance = _measurement(activity.get("distance"))
        if distance is None:
            return f"{UNAVAILABLE} | {period}"
        meters += distance
    return f"{meters / 1000:.2f} km ({meters / 1609.344:.2f} mi) | {period}"


def _fetch_sleep_summaries(client: Any, today: date) -> list[Any]:
    records = client.get_daily_sleep_summaries(today - timedelta(days=30), today)
    if not isinstance(records, list):
        raise ValueError("Unexpected wellness data from Garmin")
    return records


def _fetch_summary(
    client: Any, now: datetime, sleep_data: list[Any], history: Iterable[dict[str, Any]]
) -> dict[str, str]:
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

    return {
        "VO₂ max": vo2_text,
        "Today's steps": str(steps) if steps is not None else UNAVAILABLE,
        "Sleep": _sleep_summary(sleep_data),
        "Latest activity": _activity_summary(latest) if latest is not None else UNAVAILABLE,
        WEEKLY_MILEAGE: _weekly_mileage(client, today),
    }


def fetch_dashboard(client: Any, now: datetime) -> dict[str, str]:
    """Build the dashboard summary for the current local date."""
    return _fetch_summary(
        client, now, _fetch_sleep_summaries(client, now.date()), iter_activities(client)
    )


def _fetch_snapshot(client: Any, now: datetime) -> _DashboardSnapshot:
    today = now.date()
    sleep_data = _fetch_sleep_summaries(client, today)
    history = iter_activities(client, page_size=_ACTIVITY_HISTORY_LIMIT)
    recent = list(islice(history, _ACTIVITY_HISTORY_LIMIT))
    return _DashboardSnapshot(
        summary=_fetch_summary(client, now, sleep_data, chain(recent, history)),
        activities=[_activity_row(activity) for activity in recent],
        sleep_history=_sleep_history(sleep_data, today),
    )


def _tab_table(
    parent: ttk.Frame,
    columns: tuple[tuple[str, str, int, str], ...],
    *,
    row: int = 0,
    stretch_column: str | None = None,
) -> ttk.Treeview:
    parent.columnconfigure(0, weight=1)
    parent.rowconfigure(row, weight=1)
    table = ttk.Treeview(
        parent, columns=[column[0] for column in columns], show="headings", selectmode="browse"
    )
    for key, title, width, anchor in columns:
        table.heading(key, text=title, anchor=anchor)
        table.column(
            key,
            width=width,
            minwidth=width,
            anchor=anchor,
            stretch=key == (stretch_column or columns[0][0]),
        )
    vertical = ttk.Scrollbar(parent, orient="vertical", command=table.yview)
    horizontal = ttk.Scrollbar(parent, orient="horizontal", command=table.xview)
    table.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
    table.grid(row=row, column=0, sticky="nsew")
    vertical.grid(row=row, column=1, sticky="ns")
    horizontal.grid(row=row + 1, column=0, sticky="ew")
    return table


def run_dashboard(key_file: Path | None, timeout: float, refresh_token: bool) -> None:
    root = tk.Tk()
    root.title("Garmin dashboard")
    root.minsize(680, 350)
    frame = ttk.Frame(root, padding=18)
    frame.pack(fill="both", expand=True)
    actions = ttk.Frame(frame)
    actions.pack(fill="x")
    status = tk.StringVar(value="Last successful refresh: Never")
    message = tk.StringVar(value="Select Refresh data to load your Garmin data.")
    activity_status = tk.StringVar()
    values = {
        name: tk.StringVar(value=UNAVAILABLE)
        for name in ("VO₂ max", "Today's steps", "Sleep", "Latest activity", WEEKLY_MILEAGE)
    }
    results: queue.Queue[tuple[_DashboardSnapshot | None, str]] = queue.Queue()
    progress = ttk.Progressbar(actions, mode="indeterminate", length=110)

    def worker() -> None:
        try:
            key = discover_key(key_file)
            with authenticated_client(key, timeout, refresh_token) as client:
                data = _fetch_snapshot(client, datetime.now().astimezone())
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

    def poll() -> None:
        try:
            data, detail = results.get_nowait()
        except queue.Empty:
            root.after(100, poll)
            return
        progress.stop()
        button.state(["!disabled"])
        if data is None:
            message.set(detail + " Previous values are retained.")
        else:
            for name, value in data.summary.items():
                values[name].set(value)
            for table, rows in (
                (activity_table, data.activities),
                (sleep_table, data.sleep_history),
            ):
                table.delete(*table.get_children())
                for row in rows:
                    table.insert("", "end", values=row)
                table.yview_moveto(0)
            activity_status.set(
                f"Activities shown: {len(data.activities)}"
                if data.activities
                else "No activities recorded."
            )
            status.set(f"Last successful refresh: {detail}")
            message.set("Refresh complete.")

    def refresh() -> None:
        button.state(["disabled"])
        message.set("Refreshing Garmin data…")
        progress.start()
        threading.Thread(target=worker, daemon=True).start()
        root.after(100, poll)

    button = ttk.Button(actions, text="Refresh data", command=refresh)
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
    ttk.Label(activities, textvariable=activity_status).grid(
        row=0, column=0, sticky="w", pady=(0, 6)
    )
    activity_table = _tab_table(
        activities,
        (
            ("start", "Local start", 120, "w"),
            ("name", "Name", 165, "w"),
            ("type", "Type", 115, "w"),
            ("duration", "Duration", 75, "e"),
            ("distance", "Distance (km)", 90, "e"),
            ("average_hr", "Avg. HR (bpm)", 95, "e"),
            ("max_hr", "Max HR (bpm)", 95, "e"),
            ("calories", "Calories (kcal)", 95, "e"),
            ("max_speed", "Max speed (km/h)", 115, "e"),
        ),
        row=1,
        stretch_column="name",
    )

    sleep = ttk.Frame(tabs, padding=8)
    tabs.add(sleep, text="Sleep")
    sleep_table = _tab_table(
        sleep,
        (
            ("date", "Sleep date", 85, "w"),
            ("start", "Start time", 120, "w"),
            ("end", "End time", 120, "w"),
            ("total", "Duration", 82, "e"),
            ("deep", "Deep sleep", 82, "e"),
            ("light", "Light sleep", 82, "e"),
            ("rem", "REM", 82, "e"),
            ("awake", "Awake", 82, "e"),
        ),
    )
    root.mainloop()
