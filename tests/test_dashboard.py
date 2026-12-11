from datetime import UTC, date, datetime
from unittest.mock import MagicMock

import pytest
from garmin_personal_api import HttpError

from garmin_workouts.dashboard import (
    _activity_row,
    _fetch_sleep_rows,
    _fetch_snapshot,
    _parse_date_range,
    fetch_dashboard,
)


def test_dashboard_uses_latest_activity_with_vo2_and_latest_sleep():
    client = MagicMock()
    client.get_daily_steps.return_value = [
        {"calendarDate": "2026-11-20", "totalSteps": 5250},
        {"calendarDate": "2026-11-21", "totalSteps": 0},
    ]
    client.get_daily_sleep_summaries.return_value = [
        {"calendarDate": "2026-11-19", "sleepTimeSeconds": 27000},
        {
            "calendarDate": "2026-11-20",
            "sleepTimeSeconds": 28800,
            "deepSleepSeconds": 5401,
            "remSleepSeconds": 7199,
            "lightSleepSeconds": 16200,
            "awakeSleepSeconds": 572,
            "sleepStartTimestampLocal": "2026-11-19T23:12:34.250+01:00",
            "sleepEndTimestampLocal": 1795159316789,
        },
        {"calendarDate": "2026-11-21", "sleepScores": {"overall": {"value": 83}}},
    ]
    recent_activities = [
        {
            "activityId": 2,
            "activityName": "Walk",
            "startTimeLocal": "2026-11-21 10:00",
            "activityType": {"typeKey": "walking"},
            "distance": 3210,
            "duration": 2105.3,
            "averageHR": 128.5,
            "calories": 160,
            "vO2MaxValue": float("nan"),
        },
        {
            "activityId": 1,
            "distance": 5000,
            "startTimeLocal": "2026-11-19T10:00:41.123+01:00",
            "vO2MaxValue": 48,
            "activityType": {"typeKey": "running"},
        },
    ]
    client.get.side_effect = [recent_activities, [recent_activities[1]], []]
    result = fetch_dashboard(client, datetime(2026, 11, 21, tzinfo=UTC))
    assert result["Today's steps"] == "0"
    assert result["Sleep"] == (
        "Total time: 08:00 | Deep sleep: 01:30 | REM: 01:59\n"
        "Light sleep: 04:30 | Awake: 00:09\n"
        "Start: 2026-11-19 23:12 | End: 2026-11-20 07:21"
    )
    assert result["VO₂ max"] == "48 | Good"
    assert result["Latest activity"] == (
        "Walk | 2026-11-21 10:00:00\n"
        "Distance: 3.21 km | Duration: 0:35:05 | Avg. heart rate: 128.5 bpm | Calories: 160 kcal"
    )
    assert result["Weekly mileage"] == "5.00 km (3.11 mi) | 2026-11-16 to 2026-11-21"


@pytest.mark.parametrize("heart_rate", [None, 0])
def test_latest_activity_omits_unavailable_heart_rate(heart_rate):
    client = MagicMock()
    client.get_daily_steps.return_value = []
    client.get_daily_sleep_summaries.return_value = []
    activity = {
        "activityId": 1,
        "activityName": "Strength session",
        "activityType": {"typeKey": "strength_training"},
        "startTimeLocal": "2026-11-21T12:15:30",
        "distance": 0,
        "averageHR": heart_rate,
        "calories": 0,
    }
    client.get.side_effect = [[activity], [], []]

    result = fetch_dashboard(client, datetime(2026, 11, 21, tzinfo=UTC))

    assert result["Latest activity"] == (
        "Strength session | 2026-11-21 12:15:30\n"
        "Distance: 0.00 km | Duration: Not available | Calories: 0 kcal"
    )


@pytest.mark.parametrize(
    ("value", "rating"),
    [
        (40.49, "Poor"),
        (40.5, "Fair"),
        (43.99, "Fair"),
        (44, "Good"),
        (48.29, "Good"),
        (48.3, "Excellent"),
        (53.99, "Excellent"),
        (54, "Superior"),
    ],
)
def test_dashboard_rates_vo2_max_at_each_threshold(value, rating):
    client = MagicMock()
    client.get_daily_steps.return_value = []
    client.get_daily_sleep_summaries.return_value = []
    client.get.side_effect = [[{"activityId": 1, "vO2MaxValue": value}], []]

    result = fetch_dashboard(client, datetime(2026, 11, 21, tzinfo=UTC))

    assert result["VO₂ max"] == f"{value} | {rating}"


def test_sleep_shows_available_stages_and_uses_gmt_fallback():
    client = MagicMock()
    client.get_daily_steps.return_value = []
    client.get_daily_sleep_summaries.return_value = [
        {
            "calendarDate": "2026-11-21",
            "lightSleepSeconds": 23400,
            "awakeSleepSeconds": 0,
            "remSleepSeconds": -1,
            "sleepStartTimestampLocal": "2026-11-20",
            "sleepStartTimestampGMT": "2026-11-20T23:10:15",
        }
    ]
    client.get.return_value = []

    result = fetch_dashboard(client, datetime(2026, 11, 21, 12, tzinfo=UTC))

    start = datetime(2026, 11, 20, 23, 10, 15, tzinfo=UTC).astimezone()
    assert result["Sleep"] == (
        "Total time: Not available | Deep sleep: Not available | REM: Not available\n"
        "Light sleep: 06:30 | Awake: 00:00\n"
        f"Start: {start:%Y-%m-%d %H:%M} | End: Not available"
    )


def test_sleep_history_covers_fifteen_local_dates_and_reuses_the_summary_response():
    client = MagicMock()
    client.get_daily_steps.return_value = []
    client.get_daily_sleep_summaries.return_value = [
        {"calendarDate": "2026-02-15", "sleepTimeSeconds": 21600, "awakeSleepSeconds": 0},
        {"calendarDate": "2026-02-14", "sleepTimeSeconds": 23400},
        {
            "calendarDate": "2026-03-01",
            "sleepStartTimestampLocal": "2026-02-28T23:10:59+09:00",
            "sleepEndTimestampLocal": "2026-03-01T07:05:42+09:00",
            "sleepTimeSeconds": 26159,
            "deepSleepSeconds": 3601,
            "lightSleepSeconds": 18000,
            "remSleepSeconds": 4558,
            "awakeSleepSeconds": 659,
        },
    ]
    client.get.return_value = []

    def heart_rate(day):
        if day == date(2026, 2, 27):
            raise HttpError(
                status_code=404, method="GET", url="https://example.invalid", response_text=""
            )
        return {
            date(2026, 3, 1): {"restingHeartRate": 54, "minHeartRate": 43},
            date(2026, 2, 28): {"restingHeartRate": 61},
            date(2026, 2, 15): {"restingHeartRate": 0, "minHeartRate": 47},
        }.get(day)

    client.get_daily_heart_rate.side_effect = heart_rate

    result = _fetch_snapshot(client, datetime.fromisoformat("2026-03-01T07:15:00+09:00"))

    client.get_daily_sleep_summaries.assert_called_once_with(date(2026, 1, 30), date(2026, 3, 1))
    assert len(result.sleep_history) == 15
    assert result.sleep_history[0] == (
        "2026-03-01",
        "2026-02-28 23:10",
        "2026-03-01 07:05",
        "07:15",
        "01:00",
        "05:00",
        "01:15",
        "00:10",
        "54",
    )
    assert result.sleep_history[1] == ("2026-02-28", *("Not available",) * 7, "61")
    assert result.sleep_history[2] == ("2026-02-27", *("Not available",) * 8)
    assert result.sleep_history[-1] == (
        "2026-02-15",
        "Not available",
        "Not available",
        "06:00",
        "Not available",
        "Not available",
        "Not available",
        "00:00",
        "Not available",
    )
    assert [call.args[0].isoformat() for call in client.get_daily_heart_rate.call_args_list] == [
        row[0] for row in result.sleep_history
    ]
    assert result.summary["Sleep"].startswith("Total time: 07:15")


def test_sleep_summary_can_show_a_record_from_before_the_history_tab():
    client = MagicMock()
    client.get_daily_steps.return_value = []
    client.get_daily_sleep_summaries.return_value = [
        {"calendarDate": "2026-02-14", "sleepTimeSeconds": 23400},
    ]
    client.get_daily_heart_rate.return_value = None
    client.get.return_value = []

    result = _fetch_snapshot(client, datetime(2026, 3, 1, tzinfo=UTC))

    assert result.summary["Sleep"].startswith("Total time: 06:30")
    assert all(row[1:] == ("Not available",) * 8 for row in result.sleep_history)


def test_sleep_date_range_loads_more_than_thirty_one_days_with_both_boundaries():
    client = MagicMock()
    client.get_daily_sleep_summaries.side_effect = [
        [{"calendarDate": "2026-01-01", "sleepTimeSeconds": 21600}],
        [{"calendarDate": "2026-02-04", "sleepTimeSeconds": 28800}],
    ]
    client.get_daily_heart_rate.side_effect = lambda day: (
        {"restingHeartRate": 54} if day == date(2026, 2, 4) else None
    )

    rows = _fetch_sleep_rows(client, date(2026, 12, 11), ("2026-01-01", "2026-02-04"))

    assert [call.args for call in client.get_daily_sleep_summaries.call_args_list] == [
        (date(2026, 1, 1), date(2026, 1, 31)),
        (date(2026, 2, 1), date(2026, 2, 4)),
    ]
    assert len(rows) == 35
    assert rows[0][0] == "2026-02-04" and rows[0][3] == "08:00" and rows[0][-1] == "54"
    assert rows[-1][0] == "2026-01-01" and rows[-1][3] == "06:00"
    assert [call.args[0].isoformat() for call in client.get_daily_heart_rate.call_args_list] == [
        row[0] for row in rows
    ]


def test_refresh_keeps_the_sleep_date_filter_separate_from_the_latest_sleep_summary():
    client = MagicMock()
    client.get_daily_steps.return_value = []
    client.get_daily_sleep_summaries.return_value = [
        {"calendarDate": "2026-12-11", "sleepTimeSeconds": 28800},
        {"calendarDate": "2026-12-01", "sleepTimeSeconds": 21600},
    ]
    client.get_daily_heart_rate.return_value = None
    client.get.return_value = []

    snapshot = _fetch_snapshot(
        client, datetime(2026, 12, 11, tzinfo=UTC), sleep_range=("2026-12-01", "2026-12-01")
    )

    client.get_daily_sleep_summaries.assert_called_once_with(date(2026, 11, 11), date(2026, 12, 11))
    assert snapshot.summary["Sleep"].startswith("Total time: 08:00")
    assert len(snapshot.sleep_history) == 1
    assert snapshot.sleep_history[0][0] == "2026-12-01"
    assert snapshot.sleep_history[0][3] == "06:00"


def test_dashboard_totals_running_pages_for_the_current_local_week():
    client = MagicMock()
    client.get_daily_steps.return_value = []
    client.get_daily_sleep_summaries.return_value = []
    recent_run = {"activityId": 3, "distance": 1609.344, "vO2MaxValue": 48}
    trail_run = {
        "activityId": 2,
        "activityType": {"typeKey": "trail_running"},
        "distance": 6437.376,
        "parentId": 1,
    }
    client.get.side_effect = [[recent_run], [recent_run], [recent_run, trail_run], []]

    result = fetch_dashboard(client, datetime.fromisoformat("2026-01-01T00:15:00+01:00"))

    assert result["Weekly mileage"] == "8.05 km (5.00 mi) | 2025-12-29 to 2026-01-01"
    weekly_requests = [call.kwargs["params"] for call in client.get.call_args_list[1:]]
    assert [params["start"] for params in weekly_requests] == [0, 1, 3]
    for params in weekly_requests:
        assert params["startDate"] == "2025-12-29"
        assert params["endDate"] == "2026-01-01"
        assert params["activityType"] == "running"
        assert params["excludeChildren"] == "false"


def test_activity_history_formats_metrics_and_missing_values_across_dates():
    client = MagicMock()
    client.get_daily_steps.return_value = []
    client.get_daily_sleep_summaries.return_value = []
    client.get_daily_heart_rate.return_value = None
    ride = {
        "activityId": 3,
        "activityName": "Afternoon ride",
        "activityType": {"typeKey": "cycling"},
        "startTimeLocal": "2026-01-01T15:00:41.234+01:00",
        "distance": 12345,
        "duration": 3661.7,
        "averageHR": 128.5,
        "maxHR": 171,
        "calories": 450,
        "averageSpeed": 6.5,
        "maxSpeed": 8.75,
        "vO2MaxValue": 50,
    }
    strength = {
        "activityId": 2,
        "activityName": "Strength training",
        "activityType": "strength_training",
        "startTimeLocal": "2025-12-29 10:00:00",
        "duration": 900,
        "averageHR": 0,
        "calories": 0,
        "averageSpeed": 5,
        "maxSpeed": float("nan"),
    }
    run = {
        "activityId": 1,
        "parentId": 4,
        "activityName": "Run leg",
        "activityType": {"typeKey": "running"},
        "startTimeLocal": "2026-01-01",
        "distance": 0,
        "duration": 0,
    }
    client.get.side_effect = [[ride], [ride, strength], [run], [], []]

    result = _fetch_snapshot(client, datetime(2026, 1, 1, tzinfo=UTC))

    assert result.activities == [
        (
            "2026-01-01 15:00",
            "Afternoon ride",
            "cycling",
            "01:01",
            "12.35",
            "128.5/171",
            "450",
            "NA/NA",
            "23.40/31.50",
        ),
        (
            "2025-12-29 10:00",
            "Strength training",
            "strength_training",
            "00:15",
            "NA",
            "NA/NA",
            "0",
            "NA/NA",
            "NA/NA",
        ),
        ("NA", "Run leg", "running", "00:00", "0.00", "NA/NA", "NA", "NA/NA", "NA/NA"),
    ]
    requests = [call.kwargs["params"] for call in client.get.call_args_list[:-1]]
    assert [params["start"] for params in requests] == [0, 1, 3, 4]
    for params in requests:
        assert "startDate" not in params and "endDate" not in params
        assert "activityType" not in params
        assert params["excludeChildren"] == "false"


@pytest.mark.parametrize(
    ("average", "maximum", "expected"), [(0, 170, "NA/170"), (119, None, "119/NA")]
)
def test_activity_heart_rate_preserves_each_available_value(average, maximum, expected):
    row = _activity_row({"averageHR": average, "maxHR": maximum})

    assert row[5] == expected


@pytest.mark.parametrize(
    "activity_type", ["running", "treadmill_running", "walking", "trail_running"]
)
def test_activities_show_average_and_fastest_pace_for_foot_activities(activity_type):
    row = _activity_row(
        {
            "activityType": {"typeKey": activity_type},
            "averageSpeed": 3.1,
            "maxSpeed": 4.5,
            "distance": 5000,
            "duration": 3600,
        }
    )

    assert row[-2:] == ("05:23/03:42", "NA/NA")


def test_activities_can_derive_average_pace_without_a_recorded_speed():
    row = _activity_row(
        {"activityType": "walking", "distance": 1600, "duration": 1200, "maxSpeed": 0}
    )

    assert row[-2:] == ("12:30/NA", "NA/NA")


@pytest.mark.parametrize("activity_type", ["cycling", "indoor_cycling"])
def test_activities_show_average_cycling_speed_in_kilometers_per_hour(activity_type):
    row = _activity_row({"activityType": {"typeKey": activity_type}, "averageSpeed": 7.25})

    assert row[-2:] == ("NA/NA", "26.10/NA")


def test_activities_can_derive_average_cycling_speed_from_distance_and_duration():
    row = _activity_row({"activityType": "indoor_cycling", "distance": 25000, "duration": 3600})

    assert row[-1] == "25.00/NA"
    assert _activity_row({"activityType": "indoor_cycling"})[-1] == "NA/NA"


def test_activities_keep_max_speed_when_average_is_unavailable():
    row = _activity_row({"activityType": "hiking", "averageSpeed": 1.2, "maxSpeed": 2})

    assert row[-2:] == ("NA/NA", "NA/7.20")


@pytest.mark.parametrize(("vo2_index", "offsets"), [(0, [0]), (34, [0, 30])])
def test_activity_history_caps_rows_and_can_find_older_vo2_max(vo2_index, offsets):
    client = MagicMock()
    client.get_daily_steps.return_value = []
    client.get_daily_sleep_summaries.return_value = []
    client.get_daily_heart_rate.return_value = None
    activities = [
        {"activityId": 35 - index, "activityName": f"Activity {index}"} for index in range(35)
    ]
    activities[vo2_index]["vO2MaxValue"] = 45

    def get_page(path, *, params):
        if "activityType" in params:
            return []
        offset = params["start"]
        return activities[offset : offset + params["limit"]]

    client.get.side_effect = get_page

    result = _fetch_snapshot(client, datetime(2026, 1, 1, tzinfo=UTC))

    assert [row[1] for row in result.activities] == [f"Activity {index}" for index in range(30)]
    assert result.summary["VO₂ max"] == "45 | Good"
    assert [call.kwargs["params"]["start"] for call in client.get.call_args_list[:-1]] == offsets


def test_date_range_accepts_two_dates_and_can_be_cleared():
    assert _parse_date_range(" 2024-02-29 ", "2024-02-29") == ("2024-02-29", "2024-02-29")
    assert _parse_date_range("", " ") is None


@pytest.mark.parametrize(
    ("start", "end", "error"),
    [
        ("", "2026-01-03", "both"),
        ("2026-01-01", "", "both"),
        ("2026-02-30", "2026-03-01", "YYYY-MM-DD"),
        ("20260101", "2026-01-03", "YYYY-MM-DD"),
        ("2026-01-03", "2026-01-01", "on or before"),
    ],
)
def test_date_range_rejects_missing_invalid_or_reversed_dates(start, end, error):
    with pytest.raises(ValueError, match=error):
        _parse_date_range(start, end)


def test_date_range_loads_all_pages_without_filtering_the_dashboard_summary():
    client = MagicMock()
    client.get_daily_steps.return_value = []
    client.get_daily_sleep_summaries.return_value = []
    client.get_daily_heart_rate.return_value = None
    newest = {"activityId": 100, "activityName": "Newest ride", "vO2MaxValue": 45}
    rows = [
        {"activityId": index + 1, "activityName": f"Older activity {index}"} for index in range(55)
    ]
    client.get.side_effect = [rows[:50], rows[50:], [], [newest], []]

    snapshot = _fetch_snapshot(
        client, datetime(2026, 12, 11, tzinfo=UTC), ("2026-01-01", "2026-01-31")
    )

    assert [row[1] for row in snapshot.activities] == [
        f"Older activity {index}" for index in range(55)
    ]
    assert snapshot.summary["Latest activity"].startswith("Newest ride |")
    assert snapshot.summary["VO₂ max"] == "45 | Good"
    requests = [call.kwargs["params"] for call in client.get.call_args_list]
    assert [request["start"] for request in requests[:3]] == [0, 50, 55]
    for request in requests[:3]:
        assert request["startDate"] == "2026-01-01"
        assert request["endDate"] == "2026-01-31"
        assert "activityType" not in request
    assert "startDate" not in requests[3] and "endDate" not in requests[3]


@pytest.mark.parametrize("distance", [None, -1, float("nan"), True, "5000"])
def test_dashboard_reports_unavailable_when_a_run_has_invalid_distance(distance):
    client = MagicMock()
    client.get_daily_steps.return_value = []
    client.get_daily_sleep_summaries.return_value = []
    client.get.side_effect = [[], [{"activityId": 1, "distance": distance}]]

    result = fetch_dashboard(client, datetime(2026, 11, 16, tzinfo=UTC))

    assert result["Weekly mileage"] == "Not available | 2026-11-16 to 2026-11-16"


def test_dashboard_handles_missing_values():
    client = MagicMock()
    client.get_daily_steps.return_value = []
    client.get_daily_sleep_summaries.return_value = []
    client.get.return_value = []
    result = fetch_dashboard(client, datetime(2026, 11, 21, tzinfo=UTC))
    assert result["Weekly mileage"] == "0.00 km (0.00 mi) | 2026-11-16 to 2026-11-21"
    assert result["Sleep"] == "Not available"
    assert all(
        "Not available" in result[name] for name in ("VO₂ max", "Today's steps", "Latest activity")
    )


def test_dashboard_rejects_invalid_response():
    client = MagicMock()
    client.get_daily_steps.return_value = None
    client.get_daily_sleep_summaries.return_value = []
    with pytest.raises(ValueError):
        fetch_dashboard(client, datetime(2026, 11, 21, tzinfo=UTC))
