"""Test activity decoding and chart values with synthetic recordings."""

import io
import zipfile
from datetime import UTC, datetime

import pytest
from garmin_fit_sdk import Encoder, Profile

from garmin_workouts.activity_chart import _axis, _clock, _elapsed, _reading
from garmin_workouts.activity_detail import (
    ActivityRef,
    RecordingError,
    TrackPoint,
    read_activity_detail,
)
from garmin_workouts.dashboard import _activity_history

START = 1_100_000_000


def _archive(filename, data):
    buffer = io.BytesIO()
    with zipfile.ZipFile(
        buffer, "w", compression=zipfile.ZIP_DEFLATED
    ) as archive:
        archive.writestr(filename, data)
    return buffer.getvalue()


def _fit(*messages):
    encoder = Encoder()
    for kind, fields in messages:
        encoder.on_mesg(Profile["mesg_num"][kind], fields)
    return _archive("original/recording.FIT", encoder.close())


@pytest.mark.parametrize(
    ("kind", "sport", "measurement"),
    [
        ("trail_running", "running", 400),
        ("treadmill_running", "running", 400),
        ("cycling", "cycling", 9),
        ("indoor_cycling", "cycling", 9),
        ("mountain_biking", "cycling", 9),
        ("open_water_swimming", "swimming", 40),
        ("strength_training", None, None),
        ("walking", None, None),
    ],
)
def test_recorded_samples_use_elapsed_seconds_and_sport_units(
    kind, sport, measurement
):
    data = _fit(
        ("SESSION", {"start_time": START, "timestamp": START + 123}),
        (
            "RECORD",
            {"timestamp": START + 3, "heart_rate": 139, "enhanced_speed": 2.5},
        ),
        ("RECORD", {"timestamp": START + 13, "speed": 0.0}),
        ("RECORD", {"timestamp": START + 63, "heart_rate": 155, "speed": 2.5}),
    )
    detail = read_activity_detail(ActivityRef(123, "Test", kind), data)
    assert detail.duration == 123
    assert detail.heart_rate == ((3, 139), (13, None), (63, 155))
    assert detail.sport == sport
    if sport:
        stopped = 0 if sport == "cycling" else None
        assert detail.motion == (
            (3, measurement),
            (13, stopped),
            (63, measurement),
        )
    else:
        assert detail.motion == ()


def test_pool_pace_uses_active_lengths_and_breaks_at_rests():
    data = _fit(
        (
            "SESSION",
            {"sport": "swimming", "start_time": START, "pool_length": 25},
        ),
        (
            "LENGTH",
            {
                "start_time": START,
                "total_timer_time": 30,
                "length_type": "active",
            },
        ),
        (
            "LENGTH",
            {
                "start_time": START + 30,
                "total_timer_time": 10,
                "length_type": "idle",
            },
        ),
        (
            "LENGTH",
            {
                "start_time": START + 40,
                "total_timer_time": 20,
                "avg_speed": 1.25,
            },
        ),
    )
    detail = read_activity_detail(
        ActivityRef(42, "Pool", "lap_swimming"), data
    )
    assert detail.duration == 60
    assert detail.heart_rate == ()
    assert _clock(_reading(detail.motion, 15)) == "02:00"
    assert _reading(detail.motion, 30) is None
    assert _clock(_reading(detail.motion, 40)) == "01:20"


def test_fit_positions_use_signed_semicircles_and_preserve_gaps():
    data = _fit(
        ("SESSION", {"start_time": START, "timestamp": START + 15}),
        (
            "RECORD",
            {
                "timestamp": START + 2,
                "position_lat": -(2**29),
                "position_long": -(2**30),
            },
        ),
        (
            "RECORD",
            {
                "timestamp": START + 4,
                "position_lat": 0,
                "position_long": 2**29,
            },
        ),
        ("RECORD", {"timestamp": START + 5, "heart_rate": 128}),
        (
            "RECORD",
            {
                "timestamp": START + 8,
                "position_lat": 2**28,
                "position_long": 0,
            },
        ),
        (
            "RECORD",
            {
                "timestamp": START + 16,
                "position_lat": 2**28,
                "position_long": 0,
            },
        ),
    )
    detail = read_activity_detail(ActivityRef(9, "Hike", "hiking"), data)
    assert detail.route == (
        TrackPoint(2, -45, -90, True),
        TrackPoint(4, 0, 45),
        TrackPoint(8, 22.5, 0, True),
    )
    assert detail.heart_rate[2] == (5, 128)


def test_gpx_only_track_keeps_segments_and_skips_invalid_fixes():
    data = _archive(
        "route.gpx",
        """
        <gpx xmlns="urn:gpx"><trk><trkseg>
        <trkpt lat="59" lon="18"><time>2026-01-01T10:00:00Z</time></trkpt>
        <trkpt lat="60" lon="19"><time>2026-01-01T10:00:02Z</time></trkpt>
        </trkseg><trkseg>
        <trkpt lat="59" lon="18"><time>2026-01-01T10:04:00Z</time></trkpt>
        <trkpt lat="nan" lon="4"><time>2026-01-01T10:05:00Z</time></trkpt>
        <trkpt lat="99" lon="4"><time>2026-01-01T10:05:02Z</time></trkpt>
        <trkpt lat="1" lon="181"><time>2026-01-01T10:05:04Z</time></trkpt>
        </trkseg></trk></gpx>""",
    )
    detail = read_activity_detail(ActivityRef(9, "Hike", "hiking"), data)
    assert not detail.motion and not detail.heart_rate
    assert detail.route == (
        TrackPoint(0, 59, 18, True),
        TrackPoint(2, 60, 19),
        TrackPoint(240, 59, 18, True),
    )


def test_tcx_positions_and_readings_share_the_same_time_axis():
    data = _archive(
        "route.tcx",
        """
        <Track xmlns="urn:tcx">
        <Trackpoint><Time>2026-01-01T10:00:00Z</Time></Trackpoint>
        <Trackpoint><Time>2026-01-01T10:00:07Z</Time>
        <Position><LatitudeDegrees>55.25</LatitudeDegrees>
        <LongitudeDegrees>-8.1</LongitudeDegrees></Position>
        <HeartRateBpm><Value>128</Value></HeartRateBpm>
        </Trackpoint></Track>""",
    )
    detail = read_activity_detail(ActivityRef(9, "Walk", "walking"), data)
    assert detail.route == (TrackPoint(7, 55.25, -8.1, True),)
    assert detail.heart_rate[-1] == (7, 128)


def test_repeated_legs_use_start_time_and_distance_fallback():
    data = _fit(
        (
            "SESSION",
            {"sport": "running", "start_time": START, "timestamp": START + 10},
        ),
        (
            "SESSION",
            {
                "sport": "running",
                "start_time": START + 60,
                "timestamp": START + 90,
            },
        ),
        ("RECORD", {"timestamp": START, "heart_rate": 120, "speed": 3.2}),
        (
            "RECORD",
            {"timestamp": START + 60, "heart_rate": 141, "distance": 10},
        ),
        (
            "RECORD",
            {"timestamp": START + 70, "heart_rate": 148, "distance": 50},
        ),
    )
    start = datetime(2024, 11, 8, 11, 34, 20, tzinfo=UTC)
    detail = read_activity_detail(
        ActivityRef(12, "Run", "running", start), data
    )
    assert detail.heart_rate == ((0, 141), (10, 148))
    assert detail.motion == ((0, None), (10, 250))
    assert detail.duration == 30


def test_identical_display_rows_retain_distinct_activity_references():
    history = _activity_history(
        ("2026-01-01", "2026-01-01"),
        [
            {
                "activityId": 2,
                "activityName": "Test",
                "activityType": {"typeKey": "cycling"},
            },
            {
                "activityId": "1",
                "activityName": "Test",
                "activityType": "running",
            },
        ],
    )
    assert history.rows[0] == history.rows[1]
    assert list(history.references) == ["2", "1"]
    assert history.references["1"].kind == "running"
    assert history.references["2"].identifier == 2


@pytest.mark.parametrize(
    ("filename", "content"),
    [
        (
            "ride.tcx",
            """<Trackpoint xmlns="urn:tcx"><Time>2026-01-01T10:00:00Z</Time>
            <HeartRateBpm><Value>128</Value></HeartRateBpm>
            <Extensions><Speed>5</Speed></Extensions></Trackpoint>""",
        ),
        (
            "ride.gpx",
            '<trkpt xmlns:t="urn:track"><time>2026-01-01T10:00:00Z</time>\n'
            "            <extensions><t:hr>128</t:hr><t:speed>5</t:speed>"
            "</extensions></trkpt>",
        ),
    ],
)
def test_imported_trackpoints(filename, content):
    detail = read_activity_detail(
        ActivityRef(2, "Ride", "cycling"), _archive(filename, content)
    )
    assert detail.heart_rate == ((0, 128),)
    assert detail.motion == ((0, 18),)
    assert not detail.route


@pytest.mark.parametrize(
    "content",
    [
        b"invalid",
        _archive("note.txt", ""),
        _archive("bad.fit", b"bad"),
        _fit(("RECORD", {"timestamp": START, "heart_rate": 0, "speed": 0.0})),
    ],
)
def test_bad_or_missing_recording_returns_a_specific_error(content):
    with pytest.raises(RecordingError):
        read_activity_detail(ActivityRef(1, "Run", "running"), content)


def test_chart_scales_and_formats_pace_and_elapsed_time():
    assert _clock(299.8) == "05:00"
    assert _clock(65) == "01:05"
    assert _elapsed(3665) == "1:01:05"
    for values in ([99, 101], [0], [129.8], [0.5, 23.4], [85, 200]):
        for intervals in range(1, 6):
            ticks = _axis(values, intervals, False)
            assert 0 <= ticks[0] <= min(values) <= max(values) <= ticks[-1]
            assert ticks[-1] > ticks[0]
            assert _axis(values, intervals, True) == ticks[::-1]
