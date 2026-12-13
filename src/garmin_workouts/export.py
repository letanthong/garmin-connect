"""Paginated activity retrieval and local exports."""

from __future__ import annotations

import csv
import io
import json
import os
import tempfile
import zipfile
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

from garmin_personal_api import GarminPersonalApiClient

ACTIVITIES_PATH = "/activitylist-service/activities/search/activities"
CSV_FIELDS = (
    "activityId",
    "activityName",
    "startTimeLocal",
    "startTimeGMT",
    "activityType",
    "distance_m",
    "duration_s",
    "elapsedDuration_s",
    "elevationGain_m",
    "averageHR_bpm",
    "maxHR_bpm",
    "avgPower_W",
    "calories_kcal",
)


def activity_id(value: Any) -> int:
    """Validate an activity ID before using it in a local path."""
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        raise ValueError("Garmin returned an invalid activityId")
    text = str(value)
    if not text.isascii() or not text.isdecimal() or int(text) <= 0:
        raise ValueError("Garmin returned an invalid activityId")
    return int(text)


def iter_activities(
    client: GarminPersonalApiClient,
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    activity_type: str | None = None,
    activity_subtype: str | None = None,
    page_size: int = 50,
    max_activities: int | None = None,
) -> Iterator[dict[str, Any]]:
    """Read until an empty page, even after a short page."""
    if page_size <= 0 or (max_activities is not None and max_activities <= 0):
        raise ValueError("Page size and maximum activities must be positive")
    offset = 0
    seen: set[int] = set()
    while True:
        params: dict[str, str | int] = {
            "start": offset,
            "limit": page_size,
            "sortOrder": "desc",
            "sortBy": "startLocal",
            "excludeChildren": "false",
        }
        for key, value in (
            ("startDate", start_date),
            ("endDate", end_date),
            ("activityType", activity_type),
            ("activitySubType", activity_subtype),
        ):
            if value is not None:
                params[key] = value
        page = client.get(ACTIVITIES_PATH, params=params)
        if not isinstance(page, list):
            raise ValueError(
                "Expected an array from Garmin's activity search endpoint"
            )
        if not page:
            return
        new_ids = 0
        for item in page:
            if not isinstance(item, dict):
                raise ValueError("Expected an activity object")
            identifier = activity_id(item.get("activityId"))
            if identifier in seen:
                continue
            seen.add(identifier)
            new_ids += 1
            yield item
            if max_activities is not None and len(seen) >= max_activities:
                return
        if not new_ids:
            raise ValueError(
                "Garmin repeated a page; stopped to avoid an endless download"
            )
        offset += len(page)


def atomic_write(path: Path, content: bytes) -> None:
    """Keep the original export if writing its replacement fails."""
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(
        dir=path.parent, prefix=".export-", suffix=".tmp"
    )
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(content)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def write_json(path: Path, value: Any) -> None:
    """Write indented UTF-8 JSON with a trailing newline."""
    atomic_write(
        path, (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()
    )


def write_csv(path: Path, activities: list[dict[str, Any]]) -> None:
    """Export activity summaries with units in the column names."""
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=CSV_FIELDS)
    writer.writeheader()
    measurements = {
        "distance_m": "distance",
        "duration_s": "duration",
        "elapsedDuration_s": "elapsedDuration",
        "elevationGain_m": "elevationGain",
        "averageHR_bpm": "averageHR",
        "maxHR_bpm": "maxHR",
        "avgPower_W": "avgPower",
        "calories_kcal": "calories",
    }
    for item in activities:
        row = {field: item.get(field) for field in CSV_FIELDS[:4]}
        kind = item.get("activityType")
        row["activityType"] = (
            kind.get("typeKey", "") if isinstance(kind, dict) else kind
        )
        row.update(
            {
                target: item.get(source)
                for target, source in measurements.items()
            }
        )
        # Prevent spreadsheets from treating names as formulas.
        for key, value in row.items():
            if isinstance(value, str) and value.lstrip().startswith(
                ("=", "+", "-", "@")
            ):
                row[key] = "'" + value
        writer.writerow(row)
    atomic_write(path, stream.getvalue().encode("utf-8-sig"))


def pull(
    client: GarminPersonalApiClient,
    output: Path,
    *,
    details: bool = False,
    workouts: bool = False,
    files: bool = False,
    force: bool = False,
    progress: Callable[[str], None] = print,
    **filters: Any,
) -> int:
    """Export activities and resume any optional downloads."""
    activities = list(iter_activities(client, **filters))
    write_json(output / "activities.json", activities)
    write_csv(output / "activities.csv", activities)
    progress(f"Saved {len(activities)} activity summaries in {output}")
    for index, item in enumerate(activities, 1):
        identifier = activity_id(item["activityId"])
        for enabled, folder, getter in (
            (details, "details", client.get_activity),
            (workouts, "workouts", client.get_activity_workouts),
        ):
            path = output / folder / f"{identifier}.json"
            if enabled and (force or not path.exists()):
                write_json(path, getter(identifier))
        path = output / "files" / f"{identifier}.zip"
        if files and (force or not path.exists()):
            content = client.download_activity(identifier)
            if not zipfile.is_zipfile(io.BytesIO(content)):
                raise ValueError(
                    "Garmin returned a non-ZIP download "
                    f"for activity {identifier}"
                )
            atomic_write(path, content)
        if details or workouts or files:
            progress(
                f"Processed {index}/{len(activities)}: activity {identifier}"
            )
    return len(activities)
