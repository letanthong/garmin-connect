"""Interactive GPS tracks over an optional OpenStreetMap background."""

from __future__ import annotations

import math
import tkinter as tk
import webbrowser
from bisect import bisect_right
from collections.abc import Callable
from tkinter import ttk

from .activity_detail import ActivityDetail, TrackPoint
from .map_tiles import TILE_SIZE, TileLayer

type Point = tuple[float, float]
_ROUTE = "#1459b8"
_COLORS = ("#214cbd", "#058baf", "#109457", "#e5930c", "#ce3342")


def _project(route: tuple[TrackPoint, ...]) -> list[Point]:
    """Project to Web Mercator and unwrap crossings of the date line."""
    points = []
    for fix in route:
        x = (fix.longitude + 180) / 360
        if points:
            x += round(points[-1][0] - x)
        lat = math.radians(max(-85.05112878, min(fix.latitude, 85.05112878)))
        y = (1 - math.asinh(math.tan(lat)) / math.pi) / 2
        points.append((x, y))
    return points


def _fit(points: list[Point], width: int, height: int) -> tuple[Point, int]:
    xs, ys = zip(*points, strict=True)
    left, right, top, bottom = min(xs), max(xs), min(ys), max(ys)
    center = (left + right) / 2, (top + bottom) / 2
    for zoom in range(17, 0, -1):
        scale = TILE_SIZE << zoom
        if (right - left) * scale <= width and (
            bottom - top
        ) * scale <= height:
            return center, zoom
    return center, 0


def _colors(data: ActivityDetail, metric: str) -> list[str]:
    if metric == "Route":
        return [_ROUTE] * len(data.route)
    series = data.heart_rate if metric == "Heart rate" else data.motion
    values = [value for _, value in series if value is not None]
    low, high = min(values), max(values)
    colors = []
    for fix in data.route:
        i = bisect_right(series, fix.elapsed, key=lambda row: row[0]) - 1
        value = (
            series[i][1] if i >= 0 and fix.elapsed <= series[-1][0] else None
        )
        if value is None:
            colors.append("#728197")
            continue
        fraction = (value - low) / (high - low) if high > low else 0.5
        if metric == "Pace":
            fraction = 1 - fraction
        colors.append(_COLORS[round(fraction * (len(_COLORS) - 1))])
    return colors


class ActivityMap(ttk.Frame):
    """Display the selected track with a shared chart cursor."""

    def __init__(
        self,
        parent: ttk.Frame,
        select: Callable[[float], None],
        status: ttk.Label,
    ) -> None:
        """Create the map toolbar, viewport and attribution link."""
        super().__init__(parent)
        self._select = select
        self._status = status
        self._data: ActivityDetail | None = None
        self._points: list[Point] = []
        self._pixels: list[Point] = []
        self._colors: list[str] = []
        self._center = (0.5, 0.5)
        self._zoom = 0
        self._auto_fit = True
        self._elapsed = 0.0
        self._drag: Point | None = None
        self._streets = tk.BooleanVar(self, True)
        tools = ttk.Frame(self)
        tools.pack(fill="x", pady=(0, 3))
        for label, command in (
            ("−", lambda: self._change_zoom(-1)),
            ("+", lambda: self._change_zoom(1)),
            ("Fit", self._fit_route),
        ):
            ttk.Button(tools, text=label, width=3, command=command).pack(
                side="left"
            )
        self._metric = ttk.Combobox(tools, state="readonly", width=10)
        self._metric.pack(side="left", padx=4)
        self._metric.bind("<<ComboboxSelected>>", self._recolor)
        ttk.Checkbutton(
            tools, text="Streets", variable=self._streets, command=self._draw
        ).pack(side="right")
        self._canvas = tk.Canvas(
            self,
            width=1,
            height=1,
            highlightthickness=0,
            background="#e6edf2",
            cursor="hand2",
        )
        self._canvas.pack(fill="both", expand=True)
        self._tiles = TileLayer(self._canvas)
        self._credit = tk.Label(
            self._canvas,
            text="© OpenStreetMap contributors",
            font="TkSmallCaptionFont",
            background="white",
            foreground="#155381",
            cursor="hand2",
        )
        self._credit.bind(
            "<Button-1>",
            lambda _: webbrowser.open(
                "https://www.openstreetmap.org/copyright"
            ),
        )
        self._canvas.bind("<Configure>", lambda _: self._draw())
        self._canvas.bind("<Map>", lambda _: self._draw())
        self._canvas.bind("<Unmap>", lambda _: self._tiles.stop())
        self._canvas.bind("<Destroy>", lambda _: self._tiles.stop())
        self._canvas.bind("<MouseWheel>", self._wheel)
        self._canvas.bind("<Button-1>", self._press)
        self._canvas.bind("<B1-Motion>", self._pan)
        self._canvas.bind("<ButtonRelease-1>", self._release)

    def load(self, detail: ActivityDetail) -> None:
        """Fit a new route and offer only recorded color metrics."""
        self._tiles.stop()
        self._data = detail
        self._points = _project(detail.route)
        self._auto_fit = True
        self._elapsed = 0
        self._drag = None
        options = ["Route"]
        if detail.heart_rate:
            options.append("Heart rate")
        if detail.motion:
            options.append("Speed" if detail.sport == "cycling" else "Pace")
        self._metric.configure(values=options)
        self._metric.current(0)
        self._recolor()

    def _recolor(self, event: tk.Event | None = None) -> None:
        if not self._data:
            return
        metric = self._metric.get()
        self._colors = _colors(self._data, metric)
        status = "No GPS data" if not self._points else ""
        if metric != "Route":
            ends = "slow to fast" if metric != "Heart rate" else "low to high"
            status = f"Blue → red · {ends}"
        self._status.configure(text=status)
        if event is not None and self._pixels:
            self._canvas.delete("track")
            self._draw_route()
            self.select_time(self._elapsed)
        else:
            self._draw()

    def _fit_route(self) -> None:
        self._auto_fit = True
        self._draw()

    def _wheel(self, event: tk.Event) -> None:
        self._change_zoom(1 if event.delta > 0 else -1, (event.x, event.y))

    def _change_zoom(self, step: int, anchor: Point | None = None) -> None:
        zoom = min(19, max(0, self._zoom + step))
        if anchor:
            dx = anchor[0] - self._canvas.winfo_width() / 2
            dy = anchor[1] - self._canvas.winfo_height() / 2 + 8
            factor = 1 / (TILE_SIZE << self._zoom) - 1 / (TILE_SIZE << zoom)
            x, y = self._center
            self._center = x + dx * factor, y + dy * factor
        self._zoom = zoom
        self._auto_fit = False
        self._draw()

    def _press(self, event: tk.Event) -> None:
        self._drag = event.x, event.y
        self._moved = False

    def _pan(self, event: tk.Event) -> None:
        if not self._drag:
            return
        dx, dy = event.x - self._drag[0], event.y - self._drag[1]
        if not self._moved and abs(dx) + abs(dy) < 4:
            return
        self._tiles.stop()
        self._moved = True
        self._auto_fit = False
        scale = TILE_SIZE << self._zoom
        x, y = self._center
        self._center = x - dx / scale, y - dy / scale
        self._canvas.move("world", dx, dy)
        self._drag = event.x, event.y

    def _release(self, event: tk.Event) -> None:
        if not self._drag or not self._data or not self._pixels:
            return
        self._drag = None
        if self._moved:
            self._draw()
        else:
            click = event.x, event.y
            index = min(
                range(len(self._pixels)),
                key=lambda i: math.dist(self._pixels[i], click),
            )
            if math.dist(self._pixels[index], click) <= 16:
                self._select(self._data.route[index].elapsed)

    def _draw(self) -> None:
        canvas = self._canvas
        self._tiles.stop()
        canvas.delete("all")
        self._pixels = []
        if not self._points or not canvas.winfo_viewable():
            return
        width, height = canvas.winfo_width(), canvas.winfo_height()
        if self._auto_fit:
            self._center, self._zoom = _fit(
                self._points, max(1, width - 32), max(1, height - 48)
            )
        scale = TILE_SIZE << self._zoom
        left = self._center[0] * scale - width / 2
        top = self._center[1] * scale - height / 2 + 8
        if self._streets.get():
            self._credit.place(relx=1, rely=1, anchor="se")
            self._tiles.show(self._zoom, left, top)
        else:
            self._credit.place_forget()
        self._pixels = [
            (x * scale - left, y * scale - top) for x, y in self._points
        ]
        self._draw_route()
        self.select_time(self._elapsed)

    def _draw_route(self) -> None:
        if not self._data:
            return
        canvas = self._canvas
        # Draw continuous runs of one color as a single canvas item.
        for outline in (True, False):
            start = 0
            for i in range(len(self._pixels)):
                last = i == len(self._pixels) - 1
                gap = last or self._data.route[i + 1].segment_start
                if not gap and (
                    outline or self._colors[i] == self._colors[start]
                ):
                    continue
                if i > start:
                    canvas.create_line(
                        self._pixels[start : i + 1],
                        width=6 if outline else 3,
                        capstyle="round",
                        joinstyle="round",
                        fill="white" if outline else self._colors[start],
                        tags=("world", "track", "route"),
                    )
                start = i + 1 if gap else i
        # Concentric rings keep both ends visible on a loop.
        first, last = self._pixels[0], self._pixels[-1]
        self._marker(
            first, 11 if math.dist(first, last) < 8 else 7, "#16824b", "start"
        )
        self._marker(last, 7, "#c5263e", "finish")

    def _marker(self, point: Point, size: int, color: str, tag: str) -> None:
        x, y = point
        self._canvas.create_oval(
            x - size,
            y - size,
            x + size,
            y + size,
            fill=color,
            outline="white",
            width=2,
            tags=("world", "track", tag),
        )

    def select_time(self, elapsed: float) -> None:
        """Move the position marker on the existing map."""
        self._elapsed = elapsed
        if not self._data or not self._pixels:
            return
        self._canvas.delete("position")
        route = self._data.route
        i = bisect_right(route, elapsed, key=lambda p: p.elapsed) - 1
        if i < 0 or elapsed > route[-1].elapsed:
            return
        if i + 1 < len(route) and route[i + 1].segment_start:
            if elapsed > route[i].elapsed:
                return
        self._marker(self._pixels[i], 3, "#17233c", "position")
