from datetime import UTC, date, datetime
from unittest.mock import MagicMock

import pytest
from garmin_personal_api import HttpError

from garmin_workouts.dashboard import (
    TODAYS_ACTIVITIES,
    _activity_row,
    _fetch_mileage,
    _fetch_sleep_rows,
    _fetch_snapshot,
    _parse_date_range,
    fetch_dashboard,
)


def test_dashboard_shows_all_todays_activities_with_latest_vo2_and_sleep():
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
            "activityId": 3,
            "activityName": "Morning ride",
            "startTimeLocal": "2026-11-21T07:15:30",
            "distance": 6000,
            "duration": 1200,
            "calories": 100,
            "parentId": 4,
        },
        {
            "activityId": 1,
            "activityName": "Earlier run",
            "distance": 5000,
            "duration": 1550,
            "calories": 275,
            "startTimeLocal": "2026-11-19T10:00:41.123+01:00",
            "vO2MaxValue": 48,
            "activityType": {"typeKey": "running"},
        },
    ]
    client.get.side_effect = [
        recent_activities,
        [recent_activities[-1]],
        [],
        [],
        [],
        recent_activities[:2],
        [],
    ]
    result = fetch_dashboard(client, datetime(2026, 11, 21, tzinfo=UTC))
    assert result["Today's steps"] == "0"
    assert result["Sleep"] == (
        "Total time: 08:00 | Deep sleep: 01:30 | REM: 01:59\n"
        "Light sleep: 04:30 | Awake: 00:09\n"
        "Start: 2026-11-19 23:12 | End: 2026-11-20 07:21"
    )
    assert result["VO₂ max"] == "48 mL/(kg·min) | Good"
    assert result[TODAYS_ACTIVITIES] == (
        "Walk | 2026-11-21 10:00:00\n"
        "Distance: 3.21 km | Duration: 0:35:05 | Avg. heart rate: 128.5 bpm | "
        "Calories burned: 160 kcal\n\n"
        "Morning ride | 2026-11-21 07:15:30\n"
        "Distance: 6.00 km | Duration: 0:20:00 | Calories burned: 100 kcal"
    )
    assert result["Weekly totals"].splitlines()[:2] == [
        "2026-11-16 to 2026-11-21",
        "Running: 5.00 km | Duration: 00:25 | Calories burned: 275 kcal",
    ]


@pytest.mark.parametrize("heart_rate", [None, 0])
def test_todays_activity_omits_unavailable_heart_rate(heart_rate):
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
    client.get.side_effect = [[activity], [], [], [], [], [activity], []]

    result = fetch_dashboard(client, datetime(2026, 11, 21, tzinfo=UTC))

    assert result[TODAYS_ACTIVITIES] == (
        "Strength session | 2026-11-21 12:15:30\n"
        "Distance: 0.00 km | Duration: Not available | Calories burned: 0 kcal"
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
    client.get.side_effect = [[{"activityId": 1, "vO2MaxValue": value}], [], [], [], []]

    result = fetch_dashboard(client, datetime(2026, 11, 21, tzinfo=UTC))

    assert result["VO₂ max"] == f"{value} mL/(kg·min) | {rating}"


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


def test_sleep_history_covers_current_local_week_and_reuses_the_summary_response():
    client = MagicMock()
    client.get_daily_steps.return_value = []
    client.get_daily_sleep_summaries.return_value = [
        {"calendarDate": "2026-02-23", "sleepTimeSeconds": 21600, "awakeSleepSeconds": 0},
        {"calendarDate": "2026-02-22", "sleepTimeSeconds": 23400},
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
            date(2026, 2, 23): {"restingHeartRate": 0, "minHeartRate": 47},
        }.get(day)

    client.get_daily_heart_rate.side_effect = heart_rate

    result = _fetch_snapshot(client, datetime.fromisoformat("2026-03-01T07:15:00+09:00"))

    client.get_daily_sleep_summaries.assert_called_once_with(date(2026, 1, 30), date(2026, 3, 1))
    assert len(result.sleep_history) == 7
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
        "2026-02-23",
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


def test_dashboard_totals_running_cycling_and_strength_pages_for_the_current_local_week():
    client = MagicMock()
    client.get_daily_steps.return_value = []
    client.get_daily_sleep_summaries.return_value = []
    recent_run = {
        "activityId": 3,
        "distance": 1609.344,
        "duration": 1800.9,
        "calories": 150,
        "vO2MaxValue": 48,
    }
    trail_run = {
        "activityId": 2,
        "activityType": {"typeKey": "trail_running"},
        "distance": 6437.376,
        "duration": 2400.1,
        "calories": 450,
        "parentId": 1,
    }
    indoor_ride = {
        "activityId": 4,
        "activityType": {"typeKey": "indoor_cycling"},
        "distance": 10000,
        "duration": 900,
        "calories": 225,
    }
    outdoor_ride = {
        "activityId": 5,
        "activityType": {"typeKey": "road_cycling"},
        "distance": 22000,
        "duration": 3600,
        "calories": 580,
    }
    multisport_parent = {"activityId": 1, "isParent": True, "distance": 50000}
    strength = {"activityId": 6, "distance": 0, "duration": 2701, "calories": 180}
    client.get.side_effect = [
        [recent_run],
        [recent_run],
        [recent_run, trail_run],
        [],
        [indoor_ride, multisport_parent],
        [outdoor_ride],
        [],
        [strength],
        [],
        [],
    ]

    result = fetch_dashboard(client, datetime.fromisoformat("2026-01-01T00:15:00+01:00"))

    assert result["Weekly totals"].splitlines() == [
        "2025-12-29 to 2026-01-01",
        "Running: 8.05 km | Duration: 01:10 | Calories burned: 600 kcal",
        "Cycling: 32.00 km | Duration: 01:15 | Calories burned: 805 kcal",
        "Weight training: 0.00 km | Duration: 00:45 | Calories burned: 180 kcal",
    ]
    weekly_requests = [call.kwargs["params"] for call in client.get.call_args_list[1:-1]]
    assert [params["start"] for params in weekly_requests] == [0, 1, 3, 0, 2, 3, 0, 1]
    for params in weekly_requests:
        assert params["startDate"] == "2025-12-29"
        assert params["endDate"] == "2026-01-01"
        assert params["excludeChildren"] == "false"
    assert [params.get("activityType") for params in weekly_requests] == [
        "running",
        "running",
        "running",
        "cycling",
        "cycling",
        "cycling",
        None,
        None,
    ]
    assert [params.get("activitySubType") for params in weekly_requests] == [None] * 6 + [
        "strength_training",
        "strength_training",
    ]


def test_mileage_counts_and_totals_all_matching_activities_in_the_selected_range():
    client = MagicMock()
    first_run = {"activityId": 1, "distance": 3000, "duration": 1140, "calories": 160}
    second_run = {"activityId": 2, "distance": 2000, "duration": 900, "calories": 90}
    rides = [
        {"activityId": index, "distance": 1000, "duration": 300, "calories": 40}
        for index in range(10, 65)
    ]

    def get_page(path, *, params):
        assert (params["startDate"], params["endDate"]) == ("2026-01-01", "2026-02-15")
        offset = params["start"]
        if params.get("activityType") == "running":
            return {
                0: [first_run, {"activityId": 3, "isParent": True}],
                2: [first_run, second_run],
            }.get(offset, [])
        if params.get("activityType") == "cycling":
            return rides[offset : offset + params["limit"]]
        assert params["activitySubType"] == "strength_training"
        return [{"activityId": 4, "duration": 1800, "calories": 180}] if offset == 0 else []

    client.get.side_effect = get_page

    result = _fetch_mileage(client, ("2026-01-01", "2026-02-15"))

    assert result.period == ("2026-01-01", "2026-02-15")
    assert result.rows == [
        ("Running", "2", "00:34", "5.00", "250"),
        ("Cycling", "55", "04:35", "55.00", "2200"),
        ("Weight training", "1", "00:30", "Not available", "180"),
    ]


@pytest.mark.parametrize(
    "custom_ranges",
    [
        (),
        (("2026-12-07", "2026-12-11"),),
        (
            ("2026-07-01", "2026-07-31"),
            ("2026-01-01", "2026-01-31"),
            ("2026-12-07", "2026-12-11"),
            ("2026-01-01", "2026-01-31"),
        ),
    ],
)
def test_dashboard_refreshes_default_and_custom_mileage_periods_in_load_order(custom_ranges):
    client = MagicMock()
    client.get_daily_steps.return_value = []
    client.get_daily_sleep_summaries.return_value = []
    client.get_daily_heart_rate.return_value = None
    week = ("2026-12-07", "2026-12-11")
    month = ("2026-12-01", "2026-12-11")
    year_to_date = ("2026-01-01", "2026-12-11")
    annual = ("2025-01-01", "2025-12-31")
    runs_by_date = {
        "2026-12-11": 5000,
        "2026-12-01": 2000,
        "2026-01-01": 3000,
        "2025-12-31": 8000,
        "2025-01-01": 6000,
        "2024-12-31": 1000,
    }

    def get_page(path, *, params):
        if params.get("activityType") != "running" or params["start"]:
            return []
        return [
            {"activityId": index, "distance": distance, "duration": 3600, "calories": 310}
            for index, (day, distance) in enumerate(runs_by_date.items(), start=1)
            if params["startDate"] <= day <= params["endDate"]
        ]

    client.get.side_effect = get_page

    snapshot = _fetch_snapshot(
        client, datetime(2026, 12, 11, tzinfo=UTC), mileage_ranges=custom_ranges
    )

    assert snapshot.summary["Weekly totals"].splitlines()[1].startswith("Running: 5.00 km")
    assert [(label, totals.period) for label, totals in snapshot.mileage.defaults] == [
        ("Weekly", week),
        ("Monthly", month),
        ("Year to date", year_to_date),
        ("Annual", annual),
    ]
    assert [totals.rows[0] for _, totals in snapshot.mileage.defaults] == [
        ("Running", "1", "01:00", "5.00", "310"),
        ("Running", "2", "02:00", "7.00", "620"),
        ("Running", "3", "03:00", "10.00", "930"),
        ("Running", "2", "02:00", "14.00", "620"),
    ]
    assert tuple(totals.period for totals in snapshot.mileage.custom) == custom_ranges
    expected_custom_rows = {
        week: ("Running", "1", "01:00", "5.00", "310"),
        ("2026-01-01", "2026-01-31"): ("Running", "1", "01:00", "3.00", "310"),
        ("2026-07-01", "2026-07-31"): ("Running", "0", "00:00", "0.00", "0"),
    }
    assert [totals.rows[0] for totals in snapshot.mileage.custom] == [
        expected_custom_rows[period] for period in custom_ranges
    ]
    queries = [call.kwargs["params"] for call in client.get.call_args_list]
    first_pages = [
        (params["startDate"], params["endDate"])
        for params in queries
        if params.get("activityType") == "running" and params["start"] == 0
    ]
    expected_periods = list(dict.fromkeys((week, month, year_to_date, annual, *custom_ranges)))
    assert first_pages == expected_periods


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
    activity_pages = iter([[ride], [ride, strength], [run], [], [ride], [ride, run], []])

    def get_page(path, *, params):
        if "activityType" in params or "activitySubType" in params:
            return []
        return next(activity_pages)

    client.get.side_effect = get_page

    result = _fetch_snapshot(client, datetime(2026, 1, 1, tzinfo=UTC))

    assert result.activities.period == ("2025-12-29", "2026-01-01")
    assert result.activities.rows == [
        (
            "2026-01-01 15:00",
            "Afternoon ride",
            "01:01",
            "12.35",
            "128.5/171",
            "450",
            "--",
            "23.40/31.50",
        ),
        (
            "2025-12-29 10:00",
            "Strength training",
            "00:15",
            "--",
            "--",
            "0",
            "--",
            "--",
        ),
        ("--", "Run leg", "00:00", "0.00", "--", "--", "--", "--"),
    ]
    requests = [
        call.kwargs["params"]
        for call in client.get.call_args_list
        if "activityType" not in call.kwargs["params"]
        and "activitySubType" not in call.kwargs["params"]
    ]
    assert [params["start"] for params in requests] == [0, 1, 3, 4, 0, 0, 2]
    for params in requests[:4]:
        assert params["startDate"] == "2025-12-29"
        assert params["endDate"] == "2026-01-01"
        assert "activityType" not in params
        assert params["excludeChildren"] == "false"
    assert "startDate" not in requests[4] and "endDate" not in requests[4]
    assert all(params["startDate"] == params["endDate"] == "2026-01-01" for params in requests[5:])


@pytest.mark.parametrize(
    ("average", "maximum", "expected"), [(0, 170, "--/170"), (119, None, "119/--")]
)
def test_activity_heart_rate_preserves_each_available_value(average, maximum, expected):
    row = _activity_row({"averageHR": average, "maxHR": maximum})

    assert row[4] == expected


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

    assert row[-2:] == ("05:23/03:42", "--")


def test_activities_can_derive_average_pace_without_a_recorded_speed():
    row = _activity_row(
        {"activityType": "walking", "distance": 1600, "duration": 1200, "maxSpeed": 0}
    )

    assert row[-2:] == ("12:30/--", "--")


@pytest.mark.parametrize("activity_type", ["cycling", "indoor_cycling"])
def test_activities_show_average_cycling_speed_in_kilometres_per_hour(activity_type):
    row = _activity_row({"activityType": {"typeKey": activity_type}, "averageSpeed": 7.25})

    assert row[-2:] == ("--", "26.10/--")


def test_activities_can_derive_average_cycling_speed_from_distance_and_duration():
    row = _activity_row({"activityType": "indoor_cycling", "distance": 25000, "duration": 3600})

    assert row[-1] == "25.00/--"
    assert _activity_row({"activityType": "indoor_cycling"})[-1] == "--"


def test_activities_keep_max_speed_when_average_is_unavailable():
    row = _activity_row({"activityType": "hiking", "averageSpeed": 1.2, "maxSpeed": 2})

    assert row[-2:] == ("--", "--/7.20")


def test_activity_history_loads_all_activities_this_week_and_can_find_older_vo2_max():
    client = MagicMock()
    client.get_daily_steps.return_value = []
    client.get_daily_sleep_summaries.return_value = []
    client.get_daily_heart_rate.return_value = None
    activities = [
        {
            "activityId": 56 - index,
            "activityName": f"Activity {index}",
            "startTimeLocal": "2026-12-07 10:00:00",
        }
        for index in range(55)
    ]
    older_activity = {
        "activityId": 1,
        "activityName": "Older activity",
        "startTimeLocal": "2026-12-06 10:00:00",
        "vO2MaxValue": 45,
    }

    def get_page(path, *, params):
        if "activityType" in params or "activitySubType" in params:
            return []
        offset = params["start"]
        history = activities if "startDate" in params else [*activities, older_activity]
        return history[offset : offset + params["limit"]]

    client.get.side_effect = get_page

    result = _fetch_snapshot(client, datetime.fromisoformat("2026-12-07T00:15:00+01:00"))

    assert result.activities.period == ("2026-12-07", "2026-12-07")
    assert [row[1] for row in result.activities.rows] == [
        f"Activity {index}" for index in range(55)
    ]
    assert [row[0] for row in result.sleep_history] == ["2026-12-07"]
    assert [
        card.split(" | ", 1)[0] for card in result.summary[TODAYS_ACTIVITIES].split("\n\n")
    ] == [f"Activity {index}" for index in range(55)]
    assert result.summary["VO₂ max"] == "45 mL/(kg·min) | Good"
    requests = [
        call.kwargs["params"]
        for call in client.get.call_args_list
        if "activityType" not in call.kwargs["params"]
        and "activitySubType" not in call.kwargs["params"]
    ]
    assert [params["start"] for params in requests] == [0, 50, 55, 0, 50, 0, 50, 55]
    for params in requests[:3] + requests[5:]:
        assert params["startDate"] == params["endDate"] == "2026-12-07"
    for params in requests[3:5]:
        assert "startDate" not in params and "endDate" not in params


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
    activity_pages = iter([rows[:50], rows[50:], [], [newest], [newest], []])

    def get_page(path, *, params):
        if "activityType" in params or "activitySubType" in params:
            return []
        return next(activity_pages)

    client.get.side_effect = get_page

    snapshot = _fetch_snapshot(
        client, datetime(2026, 12, 11, tzinfo=UTC), ("2026-01-01", "2026-01-31")
    )

    assert snapshot.activities.period == ("2026-01-01", "2026-01-31")
    assert [row[1] for row in snapshot.activities.rows] == [
        f"Older activity {index}" for index in range(55)
    ]
    assert snapshot.summary[TODAYS_ACTIVITIES].startswith("Newest ride |")
    assert snapshot.summary["VO₂ max"] == "45 mL/(kg·min) | Good"
    requests = [call.kwargs["params"] for call in client.get.call_args_list]
    assert [request["start"] for request in requests[:3]] == [0, 50, 55]
    for request in requests[:3]:
        assert request["startDate"] == "2026-01-01"
        assert request["endDate"] == "2026-01-31"
        assert "activityType" not in request
    assert "startDate" not in requests[3] and "endDate" not in requests[3]
    assert [(params["startDate"], params["endDate"]) for params in requests[7:9]] == [
        ("2026-12-11", "2026-12-11"),
        ("2026-12-11", "2026-12-11"),
    ]


@pytest.mark.parametrize("distance", [None, -1, float("nan"), True, "5000"])
def test_dashboard_reports_unavailable_when_a_run_has_invalid_distance(distance):
    client = MagicMock()
    client.get_daily_steps.return_value = []
    client.get_daily_sleep_summaries.return_value = []
    client.get.side_effect = [
        [],
        [{"activityId": 1, "distance": distance, "duration": 1200, "calories": 60}],
        [],
        [],
        [],
        [],
    ]

    result = fetch_dashboard(client, datetime(2026, 11, 16, tzinfo=UTC))

    assert result["Weekly totals"].splitlines()[1] == (
        "Running: Distance: Not available | Duration: 00:20 | Calories burned: 60 kcal"
    )


def test_dashboard_handles_missing_values():
    client = MagicMock()
    client.get_daily_steps.return_value = []
    client.get_daily_sleep_summaries.return_value = []
    client.get.return_value = []
    result = fetch_dashboard(client, datetime(2026, 11, 21, tzinfo=UTC))
    assert result["Weekly totals"].splitlines()[1:] == [
        f"{sport}: 0.00 km | Duration: 00:00 | Calories burned: 0 kcal"
        for sport in ("Running", "Cycling", "Weight training")
    ]
    assert result["Sleep"] == "Not available"
    assert all(result[name] == "Not available" for name in ("VO₂ max", "Today's steps"))
    assert result[TODAYS_ACTIVITIES] == "No activities recorded today"


def test_dashboard_reads_the_current_local_step_count_on_each_refresh():
    client = MagicMock()
    client.get_daily_sleep_summaries.return_value = []
    client.get.return_value = []
    client.get_daily_steps.side_effect = [
        [{"calendarDate": "2026-12-11", "totalSteps": 0}],
        [
            {"calendarDate": "2026-12-10", "totalSteps": 8000},
            {"calendarDate": "2026-12-11", "totalSteps": None},
            {"calendarDate": "2026-12-11", "totalSteps": 125},
        ],
    ]
    now = datetime.fromisoformat("2026-12-11T00:15:00+01:00")

    assert fetch_dashboard(client, now)["Today's steps"] == "0"
    assert fetch_dashboard(client, now)["Today's steps"] == "125"
    assert [call.args for call in client.get_daily_steps.call_args_list] == [
        (date(2026, 12, 11), date(2026, 12, 11)),
    ] * 2


def test_full_snapshot_reuses_the_step_count_fetched_at_the_start_of_an_update():
    client = MagicMock()
    client.get_daily_sleep_summaries.return_value = []
    client.get_daily_heart_rate.return_value = None
    client.get.return_value = []

    snapshot = _fetch_snapshot(client, datetime(2026, 12, 11, tzinfo=UTC), steps="125")

    assert snapshot.summary["Today's steps"] == "125"
    client.get_daily_steps.assert_not_called()


def test_dashboard_rejects_invalid_response():
    client = MagicMock()
    client.get_daily_steps.return_value = None
    client.get_daily_sleep_summaries.return_value = []
    with pytest.raises(ValueError):
        fetch_dashboard(client, datetime(2026, 11, 21, tzinfo=UTC))
