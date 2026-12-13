"""Time series from the selected activity's original recording."""

from __future__ import annotations

import io
import math
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from garmin_fit_sdk import Decoder, Stream, convert_timestamp_to_datetime

type Series = tuple[tuple[float, float | None], ...]


@dataclass(frozen=True)
class ActivityRef:
    """Identify an activity and its leg in a multisport recording."""

    identifier: int
    title: str
    kind: str
    start_utc: datetime | None = None


@dataclass(frozen=True)
class TrackPoint:
    """A GPS fix in degrees at an elapsed time in seconds."""

    elapsed: float
    latitude: float
    longitude: float
    segment_start: bool = False


@dataclass(frozen=True)
class ActivityDetail:
    """Hold timestamped readings and elapsed duration in seconds."""

    activity: ActivityRef
    sport: str | None
    duration: float
    heart_rate: Series
    motion: Series
    route: tuple[TrackPoint, ...] = ()


class RecordingError(Exception):
    """The selected activity has no readable original recording."""


def _sport(kind: str) -> str | None:
    for sport in ("running", "cycling", "swimming"):
        if kind == sport or kind.endswith("_" + sport):
            return sport
    if kind in {"mountain_biking", "gravel_biking", "e_bike_mountain"}:
        return "cycling"
    return None


def _number(value: Any) -> float | None:
    if type(value) in (float, int) and math.isfinite(value) and value >= 0:
        return value
    return None


def _motion_value(sport: str, speed: float | None) -> float | None:
    if speed is None:
        return None
    if sport == "cycling":
        return speed * 3.6
    if not speed:
        return None
    return (100 if sport == "swimming" else 1000) / speed


def _coordinates(record: dict[str, Any]) -> tuple[float, float] | None:
    if "position_lat" in record:
        # FIT stores signed semicircles. TCX and GPX use degrees.
        lat = record.get("position_lat")
        lon = record.get("position_long")
        if type(lat) is not int or type(lon) is not int:
            return None
        if lon == 0x7FFFFFFF:
            return None
        lat, lon = lat * 180 / 2**31, lon * 180 / 2**31
    else:
        lat, lon = record.get("latitude"), record.get("longitude")
    if lat is None or lon is None:
        return None
    if -90 <= lat <= 90 and -180 <= lon <= 180:
        return lat, lon
    return None


def _pool_pace(
    lengths: list[dict[str, Any]], start: float, pool: float | None
) -> Series:
    points = []
    for length in lengths:
        timestamp = _number(length.get("start_time"))
        seconds = _number(length.get("total_timer_time")) or _number(
            length.get("total_elapsed_time")
        )
        if timestamp is None or timestamp < start or not seconds:
            continue
        speed = _number(length.get("avg_speed"))
        if not speed and pool:
            speed = pool / seconds
        pace = (
            None
            if length.get("length_type") == "idle"
            else _motion_value("swimming", speed)
        )
        elapsed = timestamp - start
        if points and elapsed > points[-1][0] + 1:
            points.append((points[-1][0], None))
        points.extend(((elapsed, pace), (elapsed + seconds, pace)))
    return tuple(points)


def _fit_detail(
    activity: ActivityRef, messages: dict[str, Any]
) -> ActivityDetail:
    sessions = messages.get("session_mesgs", [])
    sport = _sport(activity.kind)
    session = sessions[0] if len(sessions) == 1 else {}
    if sport is None and session.get("sport") in (
        "running",
        "cycling",
        "swimming",
    ):
        sport = session["sport"]
    # Multiple legs of a multisport activity may share one FIT file.
    if sport and len(sessions) > 1:
        legs = [
            s
            for s in sessions
            if s.get("sport") == sport
            and _number(s.get("start_time")) is not None
        ]
        if not legs:
            raise RecordingError(
                "The recording does not contain the selected sport."
            )
        if activity.start_utc and len(legs) > 1:
            legs.sort(
                key=lambda s: abs(
                    convert_timestamp_to_datetime(s["start_time"])
                    - activity.start_utc
                )
            )
        session = legs[0]
    start = _number(session.get("start_time"))
    end = _number(session.get("timestamp"))
    records = [
        r
        for r in messages.get("record_mesgs", [])
        if (stamp := _number(r.get("timestamp"))) is not None
        and (start is None or start <= stamp)
        and (end is None or stamp <= end)
    ]
    records.sort(key=lambda r: r["timestamp"])
    lengths = [
        length
        for length in messages.get("length_mesgs", [])
        if (stamp := _number(length.get("start_time"))) is not None
        and (start is None or start <= stamp)
        and (end is None or stamp < end)
    ]
    if start is None:
        starts = [r["start_time"] for r in lengths]
        if records:
            starts.append(records[0]["timestamp"])
        start = min(starts, default=0)

    pool_pace = (
        _pool_pace(lengths, start, _number(session.get("pool_length")))
        if sport == "swimming"
        else ()
    )
    duration = max(
        _number(session.get("total_elapsed_time")) or 0, (end or start) - start
    )
    return _build_detail(activity, sport, records, start, duration, pool_pace)


def _build_detail(
    activity: ActivityRef,
    sport: str | None,
    records: list[dict[str, Any]],
    start: float,
    duration: float = 0,
    pool_pace: Series = (),
) -> ActivityDetail:
    heart_rate = []
    motion = []
    route = []
    segment_start = True
    previous_time = previous_distance = None
    for record in records:
        elapsed = record["timestamp"] - start
        coords = _coordinates(record)
        if coords is None:
            segment_start = True
        else:
            route.append(
                TrackPoint(
                    elapsed,
                    *coords,
                    segment_start or record.get("new_track", False),
                )
            )
            segment_start = False
        heart_rate.append((elapsed, _number(record.get("heart_rate")) or None))
        if not sport:
            continue
        speed = _number(record.get("enhanced_speed"))
        if speed is None:
            speed = _number(record.get("speed"))
        distance = _number(record.get("distance"))
        if distance is not None:
            if (
                speed is None
                and previous_distance is not None
                and distance >= previous_distance
                and previous_time is not None
                and elapsed > previous_time
            ):
                speed = (distance - previous_distance) / (
                    elapsed - previous_time
                )
            previous_time, previous_distance = elapsed, distance
        motion.append((elapsed, _motion_value(sport, speed)))

    if any(value is not None for _, value in pool_pace):
        motion = list(pool_pace)
    if not any(value is not None for _, value in heart_rate):
        heart_rate = []
    if not any(value is not None for _, value in motion):
        motion = []
    if not heart_rate and not motion and not route:
        raise RecordingError(
            "No heart rate, pace, speed or GPS samples were recorded."
        )
    duration = max(
        duration,
        records[-1]["timestamp"] - start if records else 0,
        motion[-1][0] if motion else 0,
    )
    return ActivityDetail(
        activity,
        sport,
        duration,
        tuple(heart_rate),
        tuple(motion),
        tuple(route),
    )


def _track_detail(activity: ActivityRef, content: bytes) -> ActivityDetail:
    """Read timestamped trackpoints from TCX or GPX activities."""
    root = ET.fromstring(content)
    records = []
    new_track = True
    for point in root.iter():
        tag = point.tag.rsplit("}", 1)[-1]
        if tag in ("Track", "trkseg"):
            new_track = True
        if tag not in ("Trackpoint", "trkpt"):
            continue
        fields = {
            e.tag.rsplit("}", 1)[-1].lower(): e.text for e in point.iter()
        }
        try:
            stamp = datetime.fromisoformat(fields.get("time") or "")
        except ValueError:
            continue
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=UTC)
        record = {"timestamp": stamp.timestamp(), "new_track": new_track}
        new_track = False
        for key, text in (
            (
                "heart_rate",
                fields.get("hr") or point.findtext("{*}HeartRateBpm/{*}Value"),
            ),
            ("speed", fields.get("speed")),
            ("distance", fields.get("distancemeters")),
            ("latitude", point.get("lat") or fields.get("latitudedegrees")),
            ("longitude", point.get("lon") or fields.get("longitudedegrees")),
        ):
            if text:
                try:
                    record[key] = float(text)
                except ValueError:
                    continue
        records.append(record)
    if not records:
        raise RecordingError("No timestamped trackpoints were recorded.")
    records.sort(key=lambda r: r["timestamp"])
    return _build_detail(
        activity, _sport(activity.kind), records, records[0]["timestamp"]
    )


def read_activity_detail(
    activity: ActivityRef, content: bytes
) -> ActivityDetail:
    """Read Garmin's original ZIP entirely in memory."""
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            for entry in sorted(
                archive.infolist(),
                key=lambda e: not e.filename.lower().endswith(".fit"),
            ):
                name = entry.filename.lower()
                if not name.endswith((".fit", ".tcx", ".gpx")):
                    continue
                if entry.file_size > 64 * 1024 * 1024:
                    raise RecordingError(
                        "The activity recording is too large to chart."
                    )
                if name.endswith((".tcx", ".gpx")):
                    return _track_detail(activity, archive.read(entry))
                stream = Stream.from_bytes_io(io.BytesIO(archive.read(entry)))
                messages, errors = Decoder(stream).read(
                    convert_datetimes_to_dates=False
                )
                if errors:
                    raise RecordingError(
                        "Could not decode the activity recording."
                    )
                if "record_mesgs" in messages or "length_mesgs" in messages:
                    return _fit_detail(activity, messages)
    except (zipfile.BadZipFile, RuntimeError, OSError, ET.ParseError) as exc:
        raise RecordingError("Could not read the activity archive.") from exc
    raise RecordingError(
        "No FIT, TCX or GPX recording is available for this activity."
    )
