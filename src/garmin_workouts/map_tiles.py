"""Load visible OpenStreetMap tiles without blocking Tk."""

from __future__ import annotations

import math
import os
import queue
import threading
import time
import tkinter as tk
from email.utils import formatdate
from pathlib import Path

import requests

from .export import atomic_write

type Tile = tuple[int, int, int]
TILE_SIZE = 256
_CACHE = (
    Path(os.getenv("LOCALAPPDATA") or Path.home() / ".cache")
    / "garmin-workouts"
    / "osm"
)
_WEEK = 7 * 24 * 3600


def _tile(session: requests.Session, key: Tile) -> bytes | None:
    zoom, x, y = key
    name = f"{zoom}/{x}/{y}.png"
    path = _CACHE / name
    headers = {"User-Agent": "GarminWorkoutsDesktop/0.21 (activity map)"}
    cached = None
    try:
        modified = path.stat().st_mtime
        cached = path.read_bytes()
        if time.time() - modified < _WEEK:
            return cached
        headers["If-Modified-Since"] = formatdate(modified, usegmt=True)
    except OSError:
        pass

    try:
        response = session.get(
            f"https://tile.openstreetmap.org/{name}",
            headers=headers,
            timeout=5,
        )
        response.raise_for_status()
    except requests.RequestException:
        return cached
    data = cached if response.status_code == 304 else response.content
    if not data or not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return cached
    if "no-store" not in response.headers.get("Cache-Control", ""):
        try:
            atomic_write(path, data)
        except OSError:
            pass
    return data


def _fetch(
    keys: list[Tile],
    results: queue.Queue[tuple[Tile, bytes | None]],
    cancelled: threading.Event,
) -> None:
    # This session never receives Garmin credentials or activity data.
    with requests.Session() as session:
        for key in keys:
            if cancelled.is_set():
                return
            results.put((key, _tile(session, key)))


class TileLayer:
    """Keep Tk images for the current viewport and cancel stale work."""

    def __init__(self, canvas: tk.Canvas) -> None:
        """Attach the background layer to a route canvas."""
        self._canvas = canvas
        self._images: dict[Tile, tk.PhotoImage] = {}
        self._cancelled = threading.Event()
        self._timer: str | None = None

    def stop(self) -> None:
        """Stop pending downloads and discard any late results."""
        self._cancelled.set()
        if self._timer is not None:
            self._canvas.after_cancel(self._timer)
            self._timer = None

    def show(self, zoom: int, left: float, top: float) -> None:
        """Draw tiles intersecting the visible area in world pixels."""
        self.stop()
        canvas = self._canvas
        count = 2**zoom
        width, height = canvas.winfo_width(), canvas.winfo_height()
        positions = {}
        for x in range(
            math.floor(left / TILE_SIZE), math.ceil((left + width) / TILE_SIZE)
        ):
            for y in range(
                max(0, math.floor(top / TILE_SIZE)),
                min(count, math.ceil((top + height) / TILE_SIZE)),
            ):
                key = zoom, x % count, y
                positions.setdefault(key, []).append(
                    (x * TILE_SIZE - left, y * TILE_SIZE - top)
                )

        def display(key: Tile) -> None:
            for x, y in positions[key]:
                canvas.create_image(
                    round(x),
                    round(y),
                    image=self._images[key],
                    anchor="nw",
                    tags=("tile", "world"),
                )
            canvas.tag_lower("tile")

        self._images = {
            k: image for k, image in self._images.items() if k in positions
        }
        for key in self._images:
            display(key)
        missing = [key for key in positions if key not in self._images]
        if not missing:
            return
        results: queue.Queue[tuple[Tile, bytes | None]] = queue.Queue()
        self._cancelled = threading.Event()
        remaining = len(missing)

        def poll() -> None:
            nonlocal remaining
            self._timer = None
            while not results.empty():
                key, data = results.get_nowait()
                remaining -= 1
                if data:
                    try:
                        self._images[key] = tk.PhotoImage(
                            master=canvas, data=data, format="png"
                        )
                    except tk.TclError:
                        continue
                    display(key)
            if remaining:
                self._timer = canvas.after(60, poll)
            elif len(self._images) < len(positions):
                canvas.create_text(
                    6,
                    5,
                    anchor="nw",
                    text="Some map tiles unavailable",
                    fill="#44546a",
                    tags="status",
                )

        def start() -> None:
            threading.Thread(
                target=_fetch,
                args=(missing, results, self._cancelled),
                daemon=True,
            ).start()
            poll()

        self._timer = canvas.after(220, start)
