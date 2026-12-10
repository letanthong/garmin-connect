from datetime import UTC, datetime
from unittest.mock import MagicMock

import pytest

from garmin_workouts.dashboard import fetch_dashboard


def test_dashboard_uses_latest_activity_with_vo2_and_latest_sleep():
    client = MagicMock()
    client.get_daily_steps.return_value = [{"calendarDate": "2026-11-21", "totalSteps": 0}]
    client.get_daily_sleep_summaries.return_value = [
        {"calendarDate": "2026-11-19", "sleepTimeSeconds": 27000},
        {
            "calendarDate": "2026-11-20",
            "sleepTimeSeconds": 28800,
            "sleepScores": {"overall": {"value": 83}},
        },
    ]
    client.get.return_value = [
        {
            "activityId": 2,
            "activityName": "Walk",
            "startTimeLocal": "2026-11-21 10:00",
            "activityType": {"typeKey": "walking"},
        },
        {
            "activityId": 1,
            "startTimeLocal": "2026-11-19 10:00",
            "vO2MaxValue": 48,
            "activityType": {"typeKey": "running"},
        },
    ]
    result = fetch_dashboard(client, datetime(2026, 11, 21, tzinfo=UTC))
    assert result["Today's steps"] == "0 | 2026-11-21 | UTC +0000"
    assert result["Sleep"] == "8h 0m | Score: 83 | 2026-11-20"
    assert result["VO₂ max"] == "48 | running activity | 2026-11-19 10:00"
    assert result["Latest activity"].startswith("Walk | walking")
    assert set(result) == {"VO₂ max", "Today's steps", "Sleep", "Latest activity"}


def test_dashboard_handles_missing_values():
    client = MagicMock()
    client.get_daily_steps.return_value = []
    client.get_daily_sleep_summaries.return_value = []
    client.get.return_value = []
    result = fetch_dashboard(client, datetime(2026, 11, 21, tzinfo=UTC))
    assert all("Not available" in value for value in result.values())


def test_dashboard_rejects_invalid_response():
    client = MagicMock()
    client.get_daily_steps.return_value = None
    client.get_daily_sleep_summaries.return_value = []
    with pytest.raises(ValueError):
        fetch_dashboard(client, datetime(2026, 11, 21, tzinfo=UTC))
