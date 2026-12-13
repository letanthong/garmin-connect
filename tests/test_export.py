"""Test activity pagination, export formats, and download recovery."""

import csv
import io
import json
import zipfile
from unittest.mock import Mock

import pytest

from garmin_workouts.export import activity_id, iter_activities, pull


def activity(identifier, **values):
    return {"activityId": identifier, "activityName": "Morning run", **values}


def client_with_pages(*pages):
    client = Mock()
    client.get.side_effect = pages
    return client


def test_pagination_continues_after_short_page_and_deduplicates():
    client = client_with_pages([activity(3)], [activity(3), activity(2)], [])
    assert [
        item["activityId"]
        for item in iter_activities(
            client,
            page_size=50,
            start_date="2026-01-01",
            activity_type="running",
        )
    ] == [3, 2]
    calls = client.get.call_args_list
    assert [call.kwargs["params"]["start"] for call in calls] == [0, 1, 3]
    assert calls[0].kwargs["params"]["startDate"] == "2026-01-01"
    assert calls[0].kwargs["params"]["activityType"] == "running"
    assert calls[0].kwargs["params"]["excludeChildren"] == "false"


def test_maximum_stops_without_fetching_another_page():
    client = client_with_pages([activity(4), activity(3), activity(2)])
    assert len(list(iter_activities(client, max_activities=2))) == 2
    assert client.get.call_count == 1


def test_repeated_page_fails_instead_of_looping():
    client = client_with_pages([activity(1)], [activity(1)])
    with pytest.raises(ValueError, match="repeated a page"):
        list(iter_activities(client))


@pytest.mark.parametrize(
    "value", [None, True, 1.5, "../../key", "-1", "0", "١"]
)
def test_invalid_id_cannot_become_a_filename(value):
    with pytest.raises(ValueError, match="invalid activityId"):
        activity_id(value)


def test_malformed_search_response_fails():
    with pytest.raises(ValueError, match="Expected an array"):
        list(iter_activities(client_with_pages({"error": "unavailable"})))


def test_empty_export_and_csv_units(tmp_path):
    assert pull(client_with_pages([]), tmp_path) == 0
    assert json.loads((tmp_path / "activities.json").read_text()) == []
    assert "distance_m" in (tmp_path / "activities.csv").read_text(
        encoding="utf-8-sig"
    )


def test_exports_preserve_json_and_escape_csv_formulas(tmp_path):
    item = activity(
        1,
        activityName="=HYPERLINK(x)",
        activityType={"typeKey": "running"},
        distance=5000,
        duration=1500,
        averageHR=120,
        avgPower=180,
        calories=250,
    )
    pull(client_with_pages([item], []), tmp_path)
    assert json.loads((tmp_path / "activities.json").read_text()) == [item]
    with (tmp_path / "activities.csv").open(
        encoding="utf-8-sig", newline=""
    ) as stream:
        row = next(csv.DictReader(stream))
    assert row["activityName"] == "'=HYPERLINK(x)"
    assert row["activityType"] == "running"
    assert row["distance_m"] == "5000"
    assert row["duration_s"] == "1500"
    assert row["averageHR_bpm"] == "120"
    assert row["maxHR_bpm"] == ""
    assert row["avgPower_W"] == "180"
    assert row["calories_kcal"] == "250"


def zip_bytes():
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr("activity.fit", b"example")
    return stream.getvalue()


def test_optional_downloads_resume_and_force(tmp_path):
    client = client_with_pages([activity(1)], [])
    client.get_activity.return_value = {
        "activityId": 1,
        "summaryDTO": {"distance": 123},
    }
    client.get_activity_workouts.return_value = []
    client.download_activity.return_value = zip_bytes()
    for force in (False, False, True):
        client.get.side_effect = [[activity(1)], []]
        pull(
            client,
            tmp_path,
            details=True,
            workouts=True,
            files=True,
            force=force,
        )
    assert client.get_activity.call_count == 2
    assert client.get_activity_workouts.call_count == 2
    assert client.download_activity.call_count == 2
    assert (tmp_path / "files/1.zip").read_bytes() == zip_bytes()
    assert json.loads((tmp_path / "workouts/1.json").read_text()) == []


def test_failed_zip_does_not_replace_existing_file(tmp_path):
    path = tmp_path / "files/1.zip"
    path.parent.mkdir()
    path.write_bytes(b"previous")
    client = client_with_pages([activity(1)], [])
    client.download_activity.return_value = b"<html>server error</html>"
    with pytest.raises(ValueError, match="non-ZIP"):
        pull(client, tmp_path, files=True, force=True)
    assert path.read_bytes() == b"previous"


def test_search_failure_leaves_previous_export_intact(tmp_path):
    path = tmp_path / "activities.json"
    path.write_text("previous")
    client = client_with_pages([activity(1)], None)
    with pytest.raises(ValueError):
        pull(client, tmp_path)
    assert path.read_text() == "previous"
