"""Test dashboard summaries, date filters, and chart data."""

from datetime import UTC, date, datetime
from unittest.mock import MagicMock

import pytest
from garmin_personal_api import HttpError

from garmin_workouts.dashboard import (
    TODAYS_ACTIVITIES,
    WEEKLY_ACTIVITY_TIME,
    _accumulated_mileage,
    _activity_row,
    _fetch_mileage,
    _fetch_mileage_report,
    _fetch_sleep_chart,
    _fetch_sleep_report,
    _fetch_snapshot,
    _fetch_vo2_history,
    _parse_date_range,
    _sleep_percentages,
    _weekly_activity_duration,
    fetch_dashboard,
)
from garmin_workouts.mileage_chart import WeeklyActivityTime
from garmin_workouts.sleep_chart import DailyHeartRate, SleepNight
from garmin_workouts.summary_indicators import Vo2Indicator
from garmin_workouts.vo2_chart import Vo2History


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
        {
            "calendarDate": "2026-11-21",
            "sleepScores": {"overall": {"value": 83}},
        },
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
        (100, "Superior"),
        (105, "Superior"),
    ],
)
def test_dashboard_rates_vo2_max_at_each_threshold(value, rating):
    client = MagicMock()
    client.get_daily_steps.return_value = []
    client.get_daily_sleep_summaries.return_value = []
    client.get.side_effect = [
        [{"activityId": 1, "vO2MaxValue": value}],
        [],
        [],
        [],
        [],
    ]

    result = fetch_dashboard(client, datetime(2026, 11, 21, tzinfo=UTC))

    assert result["VO₂ max"] == f"{value} mL/(kg·min) | {rating}"


def test_vo2_bar_spaces_rating_boundaries_evenly():
    assert Vo2Indicator._ticks == (0, 40.5, 44, 48.3, 54, 100)
    positions = [
        Vo2Indicator._position(value) for value in Vo2Indicator._ticks
    ]
    assert positions == pytest.approx([0, 0.2, 0.4, 0.6, 0.8, 1])


@pytest.mark.parametrize(
    ("value", "position"),
    [(-1, 0), (42.25, 0.3), (46.15, 0.5), (77, 0.9), (105, 1)],
)
def test_vo2_marker_tracks_value_within_rating_band(value, position):
    assert Vo2Indicator._position(value) == pytest.approx(position)


def test_vo2_history_uses_latest_valid_local_reading_per_week_across_pages():
    client = MagicMock()
    client.get.side_effect = [
        [
            {
                "activityId": 1,
                "startTimeLocal": "2026-01-04 23:59:00",
                "vO2MaxValue": 40,
            },
            {
                "activityId": 2,
                "startTimeLocal": "2026-01-05T00:01:00+02:00",
                "vO2MaxValue": 41,
            },
            {
                "activityId": 3,
                "startTimeLocal": "2026-01-25 16:00:00",
                "vO2MaxValue": 45.5,
            },
            {"activityId": 4, "startTimeLocal": "invalid", "vO2MaxValue": 99},
            {
                "activityId": 5,
                "startTimeLocal": "2025-12-31 16:00:00",
                "vO2MaxValue": 44,
            },
        ],
        [
            {
                "activityId": 6,
                "startTimeLocal": "2026-01-05 09:00:00",
                "vO2MaxValue": 42.5,
            },
            {
                "activityId": 7,
                "startTimeLocal": "2026-01-06 09:00:00",
                "vO2MaxValue": float("nan"),
            },
            {
                "activityId": 8,
                "startTimeLocal": "2026-01-25 07:00:00",
                "vO2MaxValue": 45,
            },
            {
                "activityId": 9,
                "startTimeLocal": "2026-01-26 07:00:00",
                "vO2MaxValue": 50,
            },
        ],
        [],
    ]

    history = _fetch_vo2_history(client, date(2026, 1, 25), 2026)

    assert history == Vo2History(2026, {0: 40, 1: 42.5, 3: 45.5})
    for call in client.get.call_args_list:
        params = call.kwargs["params"]
        assert (params["startDate"], params["endDate"]) == (
            "2026-01-01",
            "2026-01-25",
        )
        assert "activityType" not in params


def test_vo2_history_keeps_last_day_of_a_53_week_year_on_axis():
    client = MagicMock()
    client.get.side_effect = [
        [
            {
                "activityId": 1,
                "startTimeLocal": "2024-12-31 12:00:00",
                "vO2MaxValue": 54,
            }
        ],
        [],
    ]
    assert _fetch_vo2_history(client, date(2026, 1, 1), 2024) == Vo2History(
        2024, {52: 54}
    )
    params = client.get.call_args.kwargs["params"]
    assert (params["startDate"], params["endDate"]) == (
        "2024-01-01",
        "2024-12-31",
    )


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
        "Total time: Not available | Deep sleep: Not available "
        "| REM: Not available\n"
        "Light sleep: 06:30 | Awake: 00:00\n"
        f"Start: {start:%Y-%m-%d %H:%M} | End: Not available"
    )


def test_local_week_sleep_history_reuses_summary_response():
    client = MagicMock()
    client.get_daily_steps.return_value = []
    client.get_daily_sleep_summaries.return_value = [
        {
            "calendarDate": "2026-02-23",
            "sleepTimeSeconds": 21600,
            "awakeSleepSeconds": 0,
        },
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
                status_code=404,
                method="GET",
                url="https://example.invalid",
                response_text="",
            )
        return {
            date(2026, 3, 1): {"restingHeartRate": 54, "minHeartRate": 43},
            date(2026, 2, 28): {"restingHeartRate": 61},
            date(2026, 2, 23): {"restingHeartRate": 0, "minHeartRate": 47},
        }.get(day)

    client.get_daily_heart_rate.side_effect = heart_rate

    result = _fetch_snapshot(
        client, datetime.fromisoformat("2026-03-01T07:15:00+09:00")
    )

    client.get_daily_sleep_summaries.assert_called_once_with(
        date(2026, 1, 30), date(2026, 3, 1)
    )
    assert len(result.sleep.rows) == 7
    assert result.sleep.rows[0] == (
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
    assert result.sleep.rows[1] == ("2026-02-28", *("--",) * 7, "61")
    assert result.sleep.rows[2] == ("2026-02-27", *("--",) * 8)
    assert result.sleep.rows[-1] == (
        "2026-02-23",
        "--",
        "--",
        "06:00",
        "--",
        "--",
        "--",
        "00:00",
        "--",
    )
    assert [
        call.args[0].isoformat()
        for call in client.get_daily_heart_rate.call_args_list
    ] == [row[0] for row in result.sleep.rows]
    assert result.sleep.chart_period == (date(2026, 3, 1), date(2026, 3, 31))
    assert set(result.sleep.nights) == {date(2026, 3, 1)}
    assert result.sleep.heart_rates == {
        date(2026, 3, 1): DailyHeartRate(54, None)
    }
    night = result.sleep.nights[date(2026, 3, 1)]
    assert night.clock_window == (-2941, 25542)
    assert night.total_seconds == 26159
    assert night.stage_seconds == (3601, 18000, 4558, 659)
    assert night.stage_intervals(*night.clock_window) == (
        (-2941, 660),
        (660, 18660),
        (18660, 23218),
        (23218, 23877),
    )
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
    assert all(row[1:] == ("--",) * 8 for row in result.sleep.rows)
    assert not result.sleep.nights


@pytest.mark.parametrize(
    ("month", "last", "observed"),
    [
        (date(2024, 2, 1), date(2024, 2, 29), date(2024, 2, 29)),
        (date(2025, 2, 1), date(2025, 2, 28), date(2025, 2, 28)),
        (date(2025, 12, 1), date(2025, 12, 31), date(2025, 12, 31)),
        ("default", date(2026, 3, 31), date(2026, 3, 5)),
    ],
)
def test_sleep_month_only_requests_observed_nights(month, last, observed):
    client = MagicMock()
    first = last.replace(day=1)
    client.get_daily_sleep_summaries.return_value = [
        {"calendarDate": first.isoformat(), "sleepTimeSeconds": 21600},
        {"calendarDate": observed.isoformat(), "sleepTimeSeconds": 28800},
        {"calendarDate": "2023-02-01", "sleepTimeSeconds": 3600},
    ]

    chart = _fetch_sleep_chart(client, date(2026, 3, 5), None, month)

    assert chart.period == (first, last)
    assert set(chart.nights) == {first, observed}
    assert chart.nights[observed].total_seconds == 28800
    client.get_daily_sleep_summaries.assert_called_once_with(first, observed)
    client.get_daily_heart_rate.assert_not_called()


@pytest.mark.parametrize(
    ("window", "period", "requests"),
    [
        (date(2024, 2, 1), (date(2024, 2, 1), date(2024, 2, 29)), 3),
        ("default", (date(2026, 3, 1), date(2026, 3, 31)), 2),
        ("custom", (date(2023, 4, 1), date(2023, 4, 2)), 2),
    ],
)
def test_sleep_chart_refresh_preserves_table_and_heart_rate(
    window, period, requests
):
    client = MagicMock()
    client.get.return_value = []
    client.get_daily_steps.return_value = []
    client.get_daily_heart_rate.return_value = {"restingHeartRate": 55}
    client.get_daily_sleep_summaries.side_effect = lambda start, end: [
        {"calendarDate": end.isoformat(), "sleepTimeSeconds": 21600}
    ]
    custom = ("2023-04-01", "2023-04-02")
    snapshot = _fetch_snapshot(
        client,
        datetime(2026, 3, 5, tzinfo=UTC),
        sleep_range=custom,
        sleep_window=window,
    )

    report = snapshot.sleep
    assert report.chart_period == period
    assert report.heart_rate_period == (date(2023, 4, 1), date(2023, 4, 2))
    assert [row[0] for row in report.rows] == list(reversed(custom))
    assert report.rows[0][3] == "06:00"
    assert client.get_daily_heart_rate.call_count == 2
    assert max(report.nights) == min(period[1], date(2026, 3, 5))
    batches = client.get_daily_sleep_summaries.call_args_list
    assert len(batches) == requests


def test_sleep_range_over_31_days_includes_both_boundaries():
    client = MagicMock()
    client.get_daily_sleep_summaries.side_effect = [
        [
            {"calendarDate": "2026-01-01", "sleepTimeSeconds": 21600},
            {"calendarDate": "2026-01-30", "sleepTimeSeconds": 27000},
            {"calendarDate": "2026-01-31", "sleepTimeSeconds": 25200},
        ],
        [{"calendarDate": "2026-02-04", "sleepTimeSeconds": 28800}],
    ]
    readings = {
        date(2026, 1, 30): 58,
        date(2026, 1, 31): 63,
        date(2026, 2, 4): 54,
    }
    client.get_daily_heart_rate.side_effect = lambda day: {
        "restingHeartRate": readings.get(day)
    }

    report = _fetch_sleep_report(
        client, date(2026, 12, 11), ("2026-01-01", "2026-02-04")
    )
    rows = report.rows

    assert [
        call.args for call in client.get_daily_sleep_summaries.call_args_list
    ] == [
        (date(2026, 1, 1), date(2026, 1, 31)),
        (date(2026, 2, 1), date(2026, 2, 4)),
    ]
    assert len(rows) == 35
    assert (
        rows[0][0] == "2026-02-04"
        and rows[0][3] == "08:00"
        and rows[0][-1] == "54"
    )
    assert rows[-1][0] == "2026-01-01" and rows[-1][3] == "06:00"
    assert [
        call.args[0].isoformat()
        for call in client.get_daily_heart_rate.call_args_list
    ] == [row[0] for row in rows]
    assert report.chart_period == (date(2026, 1, 1), date(2026, 1, 30))
    assert {
        day: night.total_seconds for day, night in report.nights.items()
    } == {
        date(2026, 1, 1): 21600,
        date(2026, 1, 30): 27000,
    }
    assert report.heart_rates == {date(2026, 1, 30): DailyHeartRate(58, None)}


def test_sleep_table_reuses_daily_resting_heart_rate_from_charts():
    client = MagicMock()
    client.get_daily_sleep_summaries.return_value = []
    today = date(2026, 12, 11)
    first = date(2026, 12, 1)
    client.get_daily_heart_rate.side_effect = {
        first: {"restingHeartRate": 62},
        date(2026, 12, 2): {
            "restingHeartRate": 0,
            "minHeartRate": 48,
            "maxHeartRate": 154,
        },
        date(2026, 12, 10): {"minHeartRate": 46},
        today: {"restingHeartRate": 54, "maxHeartRate": 167},
    }.get

    report = _fetch_sleep_report(client, today, None)

    assert not report.nights
    assert report.heart_rates == {
        first: DailyHeartRate(62, None),
        date(2026, 12, 2): DailyHeartRate(None, 154),
        today: DailyHeartRate(54, 167),
    }
    assert report.rows[0][-1] == "54"
    assert report.rows[1][-1] == "--"
    assert len(report.rows) == 5
    assert [
        call.args[0].day for call in client.get_daily_heart_rate.call_args_list
    ] == list(range(11, 0, -1))


def test_sleep_chart_uses_both_selected_dates_across_months():
    client = MagicMock()
    client.get_daily_heart_rate.return_value = None
    client.get_daily_sleep_summaries.return_value = [
        {"calendarDate": "2026-11-29", "sleepTimeSeconds": 21600},
        {"calendarDate": "2026-11-30", "sleepTimeSeconds": 25200},
        {"calendarDate": "2026-12-01", "sleepTimeSeconds": 27000},
        {"calendarDate": "2026-12-02", "sleepTimeSeconds": 28800},
    ]

    report = _fetch_sleep_report(
        client, date(2026, 12, 11), ("2026-11-30", "2026-12-01")
    )

    start, end = date(2026, 11, 30), date(2026, 12, 1)
    assert report.chart_period == (start, end)
    assert set(report.nights) == {start, end}
    client.get_daily_sleep_summaries.assert_called_once_with(start, end)


def test_sleep_stage_stack_respects_local_clock_window_across_clock_changes():
    night = SleepNight(
        datetime(2026, 10, 24, 23),
        datetime(2026, 10, 25, 7),
        30600,
        (7200, 14400, 9000, 1800),
    )
    assert night.clock_window == (-3600, 25200)
    intervals = night.stage_intervals(*night.clock_window)
    assert intervals[-1][1] == pytest.approx(25200)
    assert intervals[0][1] - intervals[0][0] == pytest.approx(6400)


def test_sleep_filter_does_not_change_latest_summary_on_refresh():
    client = MagicMock()
    client.get_daily_steps.return_value = []
    client.get_daily_sleep_summaries.return_value = [
        {
            "calendarDate": "2026-12-11",
            "sleepTimeSeconds": 28800,
            "deepSleepSeconds": 6400,
            "lightSleepSeconds": 16000,
            "remSleepSeconds": 6400,
            "awakeSleepSeconds": 3200,
        },
        {"calendarDate": "2026-12-01", "sleepTimeSeconds": 21600},
    ]
    client.get_daily_heart_rate.return_value = None
    client.get.return_value = []

    snapshot = _fetch_snapshot(
        client,
        datetime(2026, 12, 11, tzinfo=UTC),
        sleep_range=("2026-12-01", "2026-12-01"),
    )

    client.get_daily_sleep_summaries.assert_called_once_with(
        date(2026, 11, 11), date(2026, 12, 11)
    )
    assert snapshot.summary["Sleep"].startswith("Total time: 08:00")
    assert snapshot.sleep_percentages == (20.0, 50.0, 20.0, 10.0)
    assert snapshot.vo2_max is None
    assert snapshot.vo2_history == Vo2History(2026, {})
    assert len(snapshot.sleep.rows) == 1
    assert snapshot.sleep.rows[0][0] == "2026-12-01"
    assert snapshot.sleep.rows[0][3] == "06:00"
    assert snapshot.sleep.chart_period == (
        date(2026, 12, 1),
        date(2026, 12, 1),
    )
    assert set(snapshot.sleep.nights) == {date(2026, 12, 1)}


@pytest.mark.parametrize(
    ("stages", "expected"),
    [
        ((1801, 3599, 1800, 0), (1801 / 72, 3599 / 72, 25.0, 0.0)),
        ((1800, 3600, 1800, 800), (22.5, 45.0, 22.5, 10.0)),
        ((1800, 3600, 1800, None), None),
        ((0, 0, 0, 0), None),
    ],
)
def test_sleep_percentages_use_unrounded_stage_durations_including_awake(
    stages, expected
):
    fields = (
        "deepSleepSeconds",
        "lightSleepSeconds",
        "remSleepSeconds",
        "awakeSleepSeconds",
    )
    record = dict(zip(fields, stages, strict=True))
    result = _sleep_percentages({"sleepTimeSeconds": 7200, **record})

    if expected is None:
        assert result is None
    else:
        assert result == pytest.approx(expected)


def test_local_week_totals_include_all_run_ride_and_strength_pages():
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
    strength = {
        "activityId": 6,
        "distance": 0,
        "duration": 2701,
        "calories": 180,
    }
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

    result = fetch_dashboard(
        client, datetime.fromisoformat("2026-01-01T00:15:00+01:00")
    )

    assert result["Weekly totals"].splitlines() == [
        "2025-12-29 to 2026-01-01",
        "Running: 8.05 km | Duration: 01:10 | Calories burned: 600 kcal",
        "Cycling: 32.00 km | Duration: 01:15 | Calories burned: 805 kcal",
        "Weight training: 0.00 km | Duration: 00:45 "
        "| Calories burned: 180 kcal",
    ]
    weekly_requests = [
        call.kwargs["params"] for call in client.get.call_args_list[1:-1]
    ]
    assert [params["start"] for params in weekly_requests] == [
        0,
        1,
        3,
        0,
        2,
        3,
        0,
        1,
    ]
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
    assert [params.get("activitySubType") for params in weekly_requests] == [
        None
    ] * 6 + [
        "strength_training",
        "strength_training",
    ]


def test_mileage_totals_all_matching_activities_in_range():
    client = MagicMock()
    first_run = {
        "activityId": 1,
        "distance": 3000,
        "duration": 1140,
        "calories": 160,
    }
    second_run = {
        "activityId": 2,
        "distance": 2000,
        "duration": 900,
        "calories": 90,
    }
    rides = [
        {
            "activityId": index,
            "distance": 1000,
            "duration": 300,
            "calories": 40,
        }
        for index in range(10, 65)
    ]

    def get_page(path, *, params):
        assert (params["startDate"], params["endDate"]) == (
            "2026-01-01",
            "2026-02-15",
        )
        offset = params["start"]
        if params.get("activityType") == "running":
            return {
                0: [first_run, {"activityId": 3, "isParent": True}],
                2: [first_run, second_run],
            }.get(offset, [])
        if params.get("activityType") == "cycling":
            return rides[offset : offset + params["limit"]]
        assert params["activitySubType"] == "strength_training"
        return (
            [{"activityId": 4, "duration": 1800, "calories": 180}]
            if offset == 0
            else []
        )

    client.get.side_effect = get_page

    result = _fetch_mileage(client, ("2026-01-01", "2026-02-15"))

    assert result.period == ("2026-01-01", "2026-02-15")
    assert result.rows == [
        ("Running", "2", "00:34", "5.00", "250"),
        ("Cycling", "55", "04:35", "55.00", "2200"),
        ("Weight training", "1", "00:30", "Not available", "180"),
    ]


def test_weekly_charts_accumulate_all_three_sports_across_a_year_boundary():
    client = MagicMock()
    friday = {
        "activityId": 4,
        "startTimeLocal": "2026-01-02T00:05:00+01:00",
        "distance": 5000,
        "duration": 2400,
    }
    trail = {
        "activityId": 3,
        "startTimeLocal": "2025-12-29 17:00:00",
        "distance": 2200,
        "duration": 1200,
        "parentId": 5,
    }
    treadmill = {
        "activityId": 2,
        "startTimeLocal": "2025-12-29 06:00:00",
        "distance": 3500,
        "duration": 1800,
    }
    parent = {
        "activityId": 5,
        "startTimeLocal": "2025-12-29 17:00:00",
        "isParent": True,
    }
    outdoor = {
        "activityId": 1,
        "activityType": {"typeKey": "road_cycling"},
        "startTimeLocal": "2025-12-30 06:00:00",
        "distance": 10000,
        "duration": 1800,
    }
    indoor = {
        "activityId": 6,
        "activityType": {"typeKey": "indoor_cycling"},
        "startTimeLocal": "2026-01-01 06:00:00",
        "distance": 15000,
        "duration": 2400,
    }
    strength = {
        "activityId": 7,
        "startTimeLocal": "2026-01-01 14:00:00",
        "duration": 2700,
    }
    client.get.side_effect = [
        [friday, trail],
        [trail, treadmill, parent],
        [],
        [indoor],
        [indoor, outdoor],
        [],
        [strength],
        [],
    ]

    totals = _fetch_mileage(
        client, ("2025-12-29", "2026-01-02"), track_weekly_series=True
    )

    running = totals.weekly_series["Running"]
    cycling = totals.weekly_series["Cycling"]
    weights = totals.weekly_series["Weight training"]
    assert (
        running.week_start
        == cycling.week_start
        == weights.week_start
        == date(2025, 12, 29)
    )
    assert running.distance_km == (5.7, 5.7, 5.7, 5.7, 10.7)
    assert running.duration_seconds == (3000, 3000, 3000, 3000, 5400)
    assert cycling.distance_km == (0, 10, 10, 25, 25)
    assert cycling.duration_seconds == (0, 1800, 1800, 4200, 4200)
    assert weights.distance_km == ()
    assert weights.duration_seconds == (0, 0, 0, 2700, 2700)
    assert totals.rows[0][1] == "3"
    assert totals.rows[0][3] == "10.70"
    assert totals.rows[0][2] == "01:30"
    assert totals.rows[1][1:4] == ("2", "01:10", "25.00")
    assert totals.rows[2][1:3] == ("1", "00:45")


@pytest.mark.parametrize(
    ("activities", "expected"),
    [
        ([], (0.0, 0.0)),
        (
            [
                {"startTimeLocal": "2026-12-07 10:00:00", "distance": 3000},
                {"startTimeLocal": "2026-12-08 10:00:00"},
            ],
            (3.0, None),
        ),
        ([{"distance": 3000}], (None, None)),
    ],
)
def test_weekly_running_distance_distinguishes_rest_days_from_missing_data(
    activities, expected
):
    assert (
        _accumulated_mileage(
            ("2026-12-07", "2026-12-08"), activities, "distance", divisor=1000
        )
        == expected
    )


def test_missing_running_duration_does_not_make_distance_unavailable():
    period = ("2026-12-07", "2026-12-09")
    runs = [
        {
            "startTimeLocal": "2026-12-07 10:00:00",
            "distance": 3000,
            "duration": 1200,
        },
        {"startTimeLocal": "2026-12-08 10:00:00", "distance": 4000},
    ]

    assert _accumulated_mileage(period, runs, "distance", divisor=1000) == (
        3,
        7,
        7,
    )
    assert _accumulated_mileage(period, runs, "duration") == (1200, None, None)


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
def test_dashboard_refreshes_default_and_custom_mileage_periods_in_load_order(
    custom_ranges,
):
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
            {
                "activityId": index,
                "startTimeLocal": f"{day} 08:00:00",
                "distance": distance,
                "duration": 3600,
                "calories": 310,
            }
            for index, (day, distance) in enumerate(
                runs_by_date.items(), start=1
            )
            if params["startDate"] <= day <= params["endDate"]
        ]

    client.get.side_effect = get_page

    snapshot = _fetch_snapshot(
        client,
        datetime(2026, 12, 11, tzinfo=UTC),
        mileage_ranges=custom_ranges,
    )

    assert (
        snapshot.summary["Weekly totals"]
        .splitlines()[1]
        .startswith("Running: 5.00 km")
    )
    running = snapshot.mileage.weekly_series["Running"]
    cycling = snapshot.mileage.weekly_series["Cycling"]
    assert running.distance_km == (0, 0, 0, 0, 5)
    assert running.duration_seconds == (0, 0, 0, 0, 3600)
    assert cycling.distance_km == cycling.duration_seconds == (0, 0, 0, 0, 0)
    assert snapshot.mileage.weekly_series[
        "Weight training"
    ].duration_seconds == (0, 0, 0, 0, 0)
    chart_period = (
        custom_ranges[-1] if custom_ranges else ("2025-12-15", "2026-12-11")
    )
    activity_weeks = snapshot.mileage.activity_weeks
    assert (
        activity_weeks[0].start.isoformat(),
        activity_weeks[-1].end.isoformat(),
    ) == chart_period
    assert sum(week.total_seconds for week in activity_weeks) == (
        3600 if custom_ranges else 14400
    )
    if not custom_ranges:
        assert len(activity_weeks) == 52
        assert activity_weeks[-1] == WeeklyActivityTime(
            date(2026, 12, 7), date(2026, 12, 11), (3600, 0, 0, 0)
        )
    assert [
        (label, totals.period) for label, totals in snapshot.mileage.defaults
    ] == [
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
    assert (
        tuple(totals.period for totals in snapshot.mileage.custom)
        == custom_ranges
    )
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
    expected_periods = list(
        dict.fromkeys(
            (week, month, year_to_date, annual, *custom_ranges, chart_period)
        )
    )
    assert first_pages == expected_periods


def test_weekly_activity_time_uses_four_sports_and_marks_unavailable_weeks():
    client = MagicMock()
    selected = ("2026-01-31", "2026-02-20")
    january = "2026-01-31 23:59:00"
    first_run = {
        "activityId": 1,
        "startTimeLocal": january,
        "duration": 1200,
        "distance": 4000,
    }
    activities = {
        "running": [
            first_run,
            {
                "activityId": 2,
                "startTimeLocal": "2026-02-02T00:01:00+01:00",
                "duration": 1800,
            },
            {
                "activityId": 3,
                "startTimeLocal": "2026-02-20 10:00:00",
                "duration": 900,
            },
        ],
        "cycling": [
            {"activityId": 4, "startTimeLocal": january, "duration": 2400},
            {"activityId": 5, "startTimeLocal": "2026-02-02 09:00:00"},
        ],
        "swimming": [
            {
                "activityId": 6,
                "startTimeLocal": january,
                "duration": 600,
                "parentId": 9,
            },
            {
                "activityId": 9,
                "startTimeLocal": january,
                "duration": 6000,
                "isParent": True,
            },
        ],
        "strength_training": [
            {"activityId": 7, "startTimeLocal": january, "duration": 600},
            first_run,
        ],
    }

    def get_page(path, *, params):
        if (
            params["start"]
            or (params["startDate"], params["endDate"]) != selected
        ):
            return []
        return activities[
            params.get("activityType") or params["activitySubType"]
        ]

    client.get.side_effect = get_page
    report = _fetch_mileage_report(client, date(2026, 4, 4), (selected,))

    assert report.activity_weeks == (
        WeeklyActivityTime(
            date(2026, 1, 31), date(2026, 2, 1), (1200, 2400, 600, 600)
        ),
        WeeklyActivityTime(date(2026, 2, 2), date(2026, 2, 8)),
        WeeklyActivityTime(date(2026, 2, 9), date(2026, 2, 15), (0, 0, 0, 0)),
        WeeklyActivityTime(
            date(2026, 2, 16), date(2026, 2, 20), (900, 0, 0, 0)
        ),
    )
    assert [week.total_seconds for week in report.activity_weeks] == [
        4800,
        None,
        0,
        900,
    ]
    queries = [call.kwargs["params"] for call in client.get.call_args_list]
    assert [
        (query["startDate"], query["endDate"])
        for query in queries
        if query.get("activityType") == "swimming" and query["start"] == 0
    ] == [selected]


def test_activity_chart_reuses_weekly_totals_when_the_same_week_is_selected():
    client = MagicMock()

    def get_page(path, *, params):
        if (
            params.get("activityType") == "running"
            and params["startDate"] == "2024-01-01"
        ):
            if params["start"] == 0:
                return [
                    {
                        "activityId": 1,
                        "startTimeLocal": "2024-01-02 09:00:00",
                        "distance": 1250,
                        "duration": 300,
                    }
                ]
        return []

    client.get.side_effect = get_page
    report = _fetch_mileage_report(
        client, date(2024, 1, 3), (("2024-01-01", "2024-01-03"),)
    )

    assert report.activity_weeks == (
        WeeklyActivityTime(date(2024, 1, 1), date(2024, 1, 3), (300, 0, 0, 0)),
    )
    assert report.weekly_series["Running"].distance_km == (0, 1.25, 1.25)
    queries = [call.kwargs["params"] for call in client.get.call_args_list]
    assert (
        sum(
            query.get("activityType") == "running"
            and query["startDate"] == "2024-01-01"
            and query["start"] == 0
            for query in queries
        )
        == 1
    )


def test_mileage_year_includes_both_partial_weeks_of_a_leap_year():
    client = MagicMock()
    runs = [
        {
            "activityId": identifier,
            "startTimeLocal": f"{day} 08:00:00",
            "duration": 600,
        }
        for identifier, day in enumerate(
            ("2011-12-31", "2012-01-01", "2012-12-31", "2013-01-01"), 1
        )
    ]

    def get_page(path, *, params):
        if params.get("activityType") == "running" and not params["start"]:
            if params["startDate"] == "2012-01-01":
                assert params["endDate"] == "2012-12-31"
                return runs
        return []

    client.get.side_effect = get_page
    report = _fetch_mileage_report(
        client, date(2026, 4, 4), mileage_window=2012
    )

    weeks = report.activity_weeks
    assert len(weeks) == 54
    assert weeks[0] == WeeklyActivityTime(
        date(2012, 1, 1), date(2012, 1, 1), (600, 0, 0, 0)
    )
    assert weeks[-1] == WeeklyActivityTime(
        date(2012, 12, 31), date(2012, 12, 31), (600, 0, 0, 0)
    )
    assert sum(week.total_seconds for week in weeks) == 1200


@pytest.mark.parametrize(
    ("window", "start", "end"),
    [
        (2026, date(2026, 1, 1), date(2026, 4, 4)),
        (2025, date(2025, 1, 1), date(2025, 12, 31)),
        ("default", date(2025, 4, 7), date(2026, 4, 4)),
        ("custom", date(2024, 5, 1), date(2024, 5, 5)),
    ],
)
def test_update_keeps_mileage_window_and_custom_totals(window, start, end):
    client = MagicMock()
    client.get.return_value = []
    client.get_daily_steps.return_value = []
    client.get_daily_sleep_summaries.return_value = []
    client.get_daily_heart_rate.return_value = None
    custom = ("2024-05-01", "2024-05-05")

    snapshot = _fetch_snapshot(
        client,
        datetime(2026, 4, 4, tzinfo=UTC),
        mileage_ranges=(custom,),
        mileage_window=window,
        vo2_year=2023,
    )

    assert snapshot.vo2_history.year == 2023
    assert snapshot.mileage.activity_weeks[0].start == start
    assert snapshot.mileage.activity_weeks[-1].end == end
    assert [totals.period for totals in snapshot.mileage.custom] == [custom]
    queries = [call.kwargs["params"] for call in client.get.call_args_list]
    assert (
        sum(
            query.get("activityType") == "running"
            and query["startDate"] == start.isoformat()
            and query["endDate"] == end.isoformat()
            and query["start"] == 0
            for query in queries
        )
        == 1
    )


def test_activity_chart_shows_last_52_weeks_through_selected_end():
    client = MagicMock()
    full_range = ("2025-01-01", "2026-04-04")
    capped_range = ("2025-04-07", "2026-04-04")
    runs = [
        {
            "activityId": 1,
            "startTimeLocal": "2025-04-06 10:00:00",
            "duration": 500,
        },
        {
            "activityId": 2,
            "startTimeLocal": "2025-04-07 10:00:00",
            "duration": 1000,
        },
        {
            "activityId": 3,
            "startTimeLocal": "2026-04-04 10:00:00",
            "duration": 2000,
        },
    ]

    def get_page(path, *, params):
        if params.get("activityType") != "running" or params["start"]:
            return []
        return [
            activity
            for activity in runs
            if params["startDate"]
            <= activity["startTimeLocal"][:10]
            <= params["endDate"]
        ]

    client.get.side_effect = get_page
    report = _fetch_mileage_report(client, date(2026, 12, 11), (full_range,))

    assert len(report.activity_weeks) == 52
    assert report.activity_weeks[0] == WeeklyActivityTime(
        date(2025, 4, 7), date(2025, 4, 13), (1000, 0, 0, 0)
    )
    assert report.activity_weeks[-1] == WeeklyActivityTime(
        date(2026, 3, 30), date(2026, 4, 4), (2000, 0, 0, 0)
    )
    assert report.custom[0].period == full_range
    assert report.custom[0].rows[0][1:3] == ("3", "00:58")
    queries = [call.kwargs["params"] for call in client.get.call_args_list]
    assert [
        (query["startDate"], query["endDate"])
        for query in queries
        if query.get("activityType") == "swimming" and query["start"] == 0
    ] == [capped_range]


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
    activity_pages = iter(
        [
            [ride],
            [ride, strength],
            [run],
            [],
            [ride],
            [ride, run],
            [],
            [ride],
            [],
        ]
    )

    def get_page(path, *, params):
        if "activityType" in params or "activitySubType" in params:
            return []
        return next(activity_pages)

    client.get.side_effect = get_page

    result = _fetch_snapshot(client, datetime(2026, 1, 1, tzinfo=UTC))

    assert result.activities.period == ("2025-12-29", "2026-01-01")
    assert result.vo2_history == Vo2History(2026, {0: 50})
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
    assert [params["start"] for params in requests] == [
        0,
        1,
        3,
        4,
        0,
        0,
        2,
        0,
        1,
    ]
    for params in requests[:4]:
        assert params["startDate"] == "2025-12-29"
        assert params["endDate"] == "2026-01-01"
        assert "activityType" not in params
        assert params["excludeChildren"] == "false"
    assert "startDate" not in requests[4] and "endDate" not in requests[4]
    assert all(
        params["startDate"] == params["endDate"] == "2026-01-01"
        for params in requests[5:]
    )


@pytest.mark.parametrize(
    ("average", "maximum", "expected"),
    [(0, 170, "--/170"), (119, None, "119/--")],
)
def test_activity_heart_rate_preserves_each_available_value(
    average, maximum, expected
):
    row = _activity_row({"averageHR": average, "maxHR": maximum})

    assert row[4] == expected


@pytest.mark.parametrize(
    "activity_type",
    ["running", "treadmill_running", "walking", "trail_running"],
)
def test_activities_show_average_and_fastest_pace_for_foot_activities(
    activity_type,
):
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
        {
            "activityType": "walking",
            "distance": 1600,
            "duration": 1200,
            "maxSpeed": 0,
        }
    )

    assert row[-2:] == ("12:30/--", "--")


@pytest.mark.parametrize("activity_type", ["cycling", "indoor_cycling"])
def test_activities_show_average_cycling_speed_in_kilometres_per_hour(
    activity_type,
):
    row = _activity_row(
        {"activityType": {"typeKey": activity_type}, "averageSpeed": 7.25}
    )

    assert row[-2:] == ("--", "26.10/--")


def test_average_cycling_speed_from_distance_and_duration():
    row = _activity_row(
        {"activityType": "indoor_cycling", "distance": 25000, "duration": 3600}
    )

    assert row[-1] == "25.00/--"
    assert _activity_row({"activityType": "indoor_cycling"})[-1] == "--"


def test_activities_keep_max_speed_when_average_is_unavailable():
    row = _activity_row(
        {"activityType": "hiking", "averageSpeed": 1.2, "maxSpeed": 2}
    )

    assert row[-2:] == ("--", "--/7.20")


def test_activity_history_loads_full_week_and_finds_older_vo2_max():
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
        history = (
            activities
            if params.get("startDate") == "2026-12-07"
            else [*activities, older_activity]
        )
        return history[offset : offset + params["limit"]]

    client.get.side_effect = get_page

    result = _fetch_snapshot(
        client, datetime.fromisoformat("2026-12-07T00:15:00+01:00")
    )

    assert result.activities.period == ("2026-12-07", "2026-12-07")
    assert [row[1] for row in result.activities.rows] == [
        f"Activity {index}" for index in range(55)
    ]
    assert [row[0] for row in result.sleep.rows] == ["2026-12-07"]
    assert [
        card.split(" | ", 1)[0]
        for card in result.summary[TODAYS_ACTIVITIES].split("\n\n")
    ] == [f"Activity {index}" for index in range(55)]
    assert result.summary["VO₂ max"] == "45 mL/(kg·min) | Good"
    assert result.vo2_max == 45
    assert result.vo2_history == Vo2History(2026, {48: 45})
    requests = [
        call.kwargs["params"]
        for call in client.get.call_args_list
        if "activityType" not in call.kwargs["params"]
        and "activitySubType" not in call.kwargs["params"]
    ]
    assert [params["start"] for params in requests] == [
        0,
        50,
        55,
        0,
        50,
        0,
        50,
        55,
        0,
        50,
        56,
    ]
    for params in requests[:3] + requests[5:8]:
        assert params["startDate"] == params["endDate"] == "2026-12-07"
    for params in requests[8:]:
        assert (params["startDate"], params["endDate"]) == (
            "2026-01-01",
            "2026-12-07",
        )
    for params in requests[3:5]:
        assert "startDate" not in params and "endDate" not in params


def test_date_range_accepts_two_dates_and_can_be_cleared():
    assert _parse_date_range(" 2024-02-29 ", "2024-02-29") == (
        "2024-02-29",
        "2024-02-29",
    )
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
def test_date_range_rejects_missing_invalid_or_reversed_dates(
    start, end, error
):
    with pytest.raises(ValueError, match=error):
        _parse_date_range(start, end)


def test_date_range_loads_all_pages_without_filtering_the_dashboard_summary():
    client = MagicMock()
    client.get_daily_steps.return_value = []
    client.get_daily_sleep_summaries.return_value = []
    client.get_daily_heart_rate.return_value = None
    newest = {
        "activityId": 100,
        "activityName": "Newest ride",
        "vO2MaxValue": 45,
        "duration": 2700,
    }
    rows = [
        {"activityId": index + 1, "activityName": f"Older activity {index}"}
        for index in range(55)
    ]
    previous = {
        "activityId": 101,
        "startTimeLocal": "2025-01-01 09:00:00",
        "vO2MaxValue": 41,
    }
    activity_pages = iter(
        [
            rows[:50],
            rows[50:],
            [],
            [newest],
            [newest],
            [],
            [newest],
            [],
            [previous],
            [],
        ]
    )

    def get_page(path, *, params):
        if "activityType" in params or "activitySubType" in params:
            return []
        return next(activity_pages)

    client.get.side_effect = get_page

    snapshot = _fetch_snapshot(
        client,
        datetime(2026, 12, 11, tzinfo=UTC),
        ("2026-01-01", "2026-01-31"),
        vo2_year=2025,
    )

    assert snapshot.activities.period == ("2026-01-01", "2026-01-31")
    assert [row[1] for row in snapshot.activities.rows] == [
        f"Older activity {index}" for index in range(55)
    ]
    assert snapshot.summary[TODAYS_ACTIVITIES].startswith("Newest ride |")
    assert snapshot.summary["VO₂ max"] == "45 mL/(kg·min) | Good"
    assert snapshot.vo2_history == Vo2History(2025, {0: 41})
    assert snapshot.summary[WEEKLY_ACTIVITY_TIME] == "00:45"
    requests = [call.kwargs["params"] for call in client.get.call_args_list]
    assert [request["start"] for request in requests[:3]] == [0, 50, 55]
    for request in requests[:3]:
        assert request["startDate"] == "2026-01-01"
        assert request["endDate"] == "2026-01-31"
        assert "activityType" not in request
    assert "startDate" not in requests[3] and "endDate" not in requests[3]
    assert [
        (params["startDate"], params["endDate"]) for params in requests[7:9]
    ] == [
        ("2026-12-11", "2026-12-11"),
        ("2026-12-11", "2026-12-11"),
    ]
    assert [
        (params["startDate"], params["endDate"]) for params in requests[9:11]
    ] == [
        ("2026-12-07", "2026-12-11"),
        ("2026-12-07", "2026-12-11"),
    ]


def test_weekly_duration_groups_and_counts_multisport_legs_once():
    client = MagicMock()
    swim = {
        "activityId": 3,
        "activityType": "open_water_swimming",
        "duration": 1800,
        "parentId": 7,
    }
    client.get.side_effect = [[swim], []]
    activities = [
        {"activityId": "1", "duration": 600},
        {"activityId": 2, "duration": 1200},
        swim,
        {
            "activityId": 4,
            "activityType": "strength_training",
            "duration": 1500,
        },
        {"activityId": 5, "activityType": "walking", "duration": 900},
        {"activityId": 7, "duration": 7200, "isParent": True},
    ]

    total, percentages = _weekly_activity_duration(
        client,
        ("2026-12-07", "2026-12-11"),
        activities,
        {1: "Running", 2: "Cycling"},
    )

    assert total == 6000
    assert percentages == pytest.approx((10, 20, 30, 40))
    for call in client.get.call_args_list:
        params = call.kwargs["params"]
        assert (
            params["startDate"],
            params["endDate"],
            params["activityType"],
        ) == (
            "2026-12-07",
            "2026-12-11",
            "swimming",
        )


@pytest.mark.parametrize(
    ("activities", "total"), [([], 0), ([{"activityId": 1}], None)]
)
def test_weekly_duration_chart_handles_no_duration_total(activities, total):
    client = MagicMock()

    assert _weekly_activity_duration(
        client, ("2026-12-07", "2026-12-11"), activities, {}
    ) == (
        total,
        None,
    )
    client.get.assert_not_called()


@pytest.mark.parametrize("distance", [None, -1, float("nan"), True, "5000"])
def test_dashboard_reports_unavailable_when_a_run_has_invalid_distance(
    distance,
):
    client = MagicMock()
    client.get_daily_steps.return_value = []
    client.get_daily_sleep_summaries.return_value = []
    client.get.side_effect = [
        [],
        [
            {
                "activityId": 1,
                "distance": distance,
                "duration": 1200,
                "calories": 60,
            }
        ],
        [],
        [],
        [],
        [],
    ]

    result = fetch_dashboard(client, datetime(2026, 11, 16, tzinfo=UTC))

    assert result["Weekly totals"].splitlines()[1] == (
        "Running: Distance: Not available | Duration: 00:20 "
        "| Calories burned: 60 kcal"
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
    assert all(
        result[name] == "Not available"
        for name in ("VO₂ max", "Today's steps")
    )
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


def test_snapshot_reuses_initial_step_count():
    client = MagicMock()
    client.get_daily_sleep_summaries.return_value = []
    client.get_daily_heart_rate.return_value = None
    client.get.return_value = []

    snapshot = _fetch_snapshot(
        client, datetime(2026, 12, 11, tzinfo=UTC), steps="125"
    )

    assert snapshot.summary["Today's steps"] == "125"
    client.get_daily_steps.assert_not_called()


def test_dashboard_rejects_invalid_response():
    client = MagicMock()
    client.get_daily_steps.return_value = None
    client.get_daily_sleep_summaries.return_value = []
    with pytest.raises(ValueError):
        fetch_dashboard(client, datetime(2026, 11, 21, tzinfo=UTC))
