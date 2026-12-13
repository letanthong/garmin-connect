"""Verify route geometry, sensor colors, and tile caching offline."""

import os
from unittest.mock import Mock

import pytest
import requests

from garmin_workouts import map_tiles
from garmin_workouts.activity_detail import (
    ActivityDetail,
    ActivityRef,
    TrackPoint,
)
from garmin_workouts.activity_map import _COLORS, _colors, _fit, _project


def test_projection_and_fit_keep_a_date_line_crossing_local():
    points = _project((TrackPoint(0, 0, 179.99), TrackPoint(5, 0.01, -179.99)))
    (x1, y1), (x2, y2) = points
    assert x2 - x1 == pytest.approx(0.02 / 360)
    assert y2 < y1 == 0.5
    center, zoom = _fit(points, 350, 240)
    assert center[0] == pytest.approx(1.0)
    assert zoom > 10
    scale = map_tiles.TILE_SIZE << zoom
    assert (x2 - x1) * scale <= 350
    assert (y1 - y2) * scale <= 240
    assert _fit(points[:1], 350, 240) == (points[0], 17)


def test_metric_colors_match_time_and_invert_pace():
    data = ActivityDetail(
        ActivityRef(2, "Run", "running"),
        "running",
        15,
        ((0, 120), (5, 165), (10, None)),
        ((0, 360), (5, 300), (10, None)),
        tuple(TrackPoint(t, 59, 18) for t in (0, 6, 10)),
    )
    assert len(set(_colors(data, "Route"))) == 1
    for metric in ("Heart rate", "Pace"):
        first, second, missing = _colors(data, metric)
        assert first == _COLORS[0]
        assert second == _COLORS[-1]
        assert missing not in _COLORS


def test_tiles_use_separate_requests_and_revalidate_the_cache(
    monkeypatch, tmp_path
):
    monkeypatch.setattr(map_tiles, "_CACHE", tmp_path)
    key = (12, 123, 456)
    png = b"\x89PNG\r\n\x1a\nexample"
    session = Mock()
    session.get.return_value = Mock(status_code=200, content=png, headers={})
    assert map_tiles._tile(session, key) == png
    assert map_tiles._tile(session, key) == png
    session.get.assert_called_once()
    args, kwargs = session.get.call_args
    assert args == ("https://tile.openstreetmap.org/12/123/456.png",)
    assert set(kwargs["headers"]) == {"User-Agent"}
    path = tmp_path / "12" / "123" / "456.png"
    os.utime(path, (1, 1))
    session.get.side_effect = requests.Timeout()
    assert map_tiles._tile(session, key) == png
    assert "If-Modified-Since" in session.get.call_args.kwargs["headers"]
    assert map_tiles._tile(session, (12, 124, 456)) is None
    session.get.side_effect = None
    session.get.return_value = Mock(status_code=304, headers={})
    assert map_tiles._tile(session, key) == png
    assert path.stat().st_mtime > 1
