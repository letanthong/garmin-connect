"""Read and display a small, local Garmin dashboard."""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from datetime import datetime, timedelta
from pathlib import Path
from tkinter import ttk
from typing import Any

import requests
from garmin_personal_api import GarminPersonalApiError, HttpError

from .cli import authenticated_client, discover_key
from .export import iter_activities

UNAVAILABLE = "Not available"


def fetch_dashboard(client: Any, now: datetime) -> dict[str, str]:
    """Build a complete snapshot; exceptions leave the previous snapshot intact."""
    today = now.date()
    date_text = today.isoformat()
    zone = now.strftime("%Z %z").strip()
    steps_data = client.get_daily_steps(today, today)
    sleep_data = client.get_daily_sleep_summaries(today - timedelta(days=30), today)
    if not isinstance(steps_data, list) or not isinstance(sleep_data, list):
        raise ValueError("Unexpected wellness data from Garmin")
    steps = next(
        (
            x.get("totalSteps")
            for x in steps_data
            if isinstance(x, dict) and x.get("calendarDate") == date_text
        ),
        None,
    )
    records = [
        x
        for x in sleep_data
        if isinstance(x, dict)
        and x.get("calendarDate")
        and (x.get("sleepTimeSeconds") is not None or x.get("sleepScores"))
    ]
    sleep = max(records, key=lambda x: x["calendarDate"], default={})
    duration = sleep.get("sleepTimeSeconds")
    duration_text = (
        f"{duration // 3600}h {(duration % 3600) // 60}m"
        if isinstance(duration, int) and duration >= 0
        else UNAVAILABLE
    )
    scores = sleep.get("sleepScores") or {}
    overall = scores.get("overall") if isinstance(scores, dict) else None
    score = overall.get("value") if isinstance(overall, dict) else None
    sleep_date = sleep.get("calendarDate", UNAVAILABLE)

    latest = None
    vo2 = None
    for activity in iter_activities(client):
        if latest is None:
            latest = activity
        if activity.get("vO2MaxValue") is not None:
            vo2 = activity
            break

    def kind(activity: dict[str, Any]) -> str:
        value = activity.get("activityType")
        if isinstance(value, dict):
            value = value.get("typeKey")
        return str(value) if value else UNAVAILABLE

    activity_text = UNAVAILABLE
    if latest:
        activity_text = " | ".join(
            str(x or UNAVAILABLE)
            for x in (latest.get("activityName"), kind(latest), latest.get("startTimeLocal"))
        )
    vo2_text = UNAVAILABLE
    if vo2:
        vo2_date = vo2.get("startTimeLocal") or UNAVAILABLE
        vo2_text = f"{vo2['vO2MaxValue']} | {kind(vo2)} activity | {vo2_date}"
    score_text = score if score is not None else UNAVAILABLE
    return {
        "VO₂ max": vo2_text,
        "Today's steps": f"{steps if steps is not None else UNAVAILABLE} | {date_text} | {zone}",
        "Sleep": f"{duration_text} | Score: {score_text} | {sleep_date}",
        "Latest activity": activity_text,
    }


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
    values = {
        name: tk.StringVar(value=UNAVAILABLE)
        for name in ("VO₂ max", "Today's steps", "Sleep", "Latest activity")
    }
    results: queue.Queue[tuple[dict[str, str] | None, str]] = queue.Queue()
    progress = ttk.Progressbar(actions, mode="indeterminate", length=110)

    def worker() -> None:
        try:
            key = discover_key(key_file)
            with authenticated_client(key, timeout, refresh_token) as client:
                data = fetch_dashboard(client, datetime.now().astimezone())
            stamp = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %Z %z")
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
            for name, value in data.items():
                values[name].set(value)
            status.set(f"Last successful refresh: {detail}")
            message.set("Refresh complete. Sleep covers the most recent 31 days.")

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
    table = ttk.Frame(frame)
    table.pack(fill="both", expand=True)
    table.columnconfigure(1, weight=1)
    for row, (name, value) in enumerate(values.items()):
        ttk.Label(table, text=name + ":").grid(row=row, column=0, sticky="nw", padx=(0, 16), pady=5)
        ttk.Label(table, textvariable=value, wraplength=470).grid(
            row=row, column=1, sticky="nw", pady=5
        )
    root.mainloop()
