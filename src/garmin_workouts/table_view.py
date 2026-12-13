"""Column sorting for dashboard tables."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Sequence
from tkinter import font, ttk
from typing import Literal

type Row = tuple[str, ...]
type SortKind = Literal[
    "text", "number", "duration", "number_pair", "duration_pair"
]

_MISSING_VALUES = frozenset({"", "--", "Not available"})
_CELL_PADDING = 16


def _sort_part(
    value: str, kind: SortKind, descending: bool
) -> tuple[bool, str | float]:
    # Keep missing values at the end in both sort directions.
    if value in _MISSING_VALUES:
        return (not descending, "")
    if kind == "text":
        return (descending, value.casefold())
    if kind == "duration":
        major, minor = value.split(":")
        return (descending, int(major) * 60 + int(minor))
    return (descending, float(value))


def _sort_key(
    value: str, kind: SortKind, descending: bool
) -> tuple[tuple[bool, str | float], ...]:
    if kind in ("number_pair", "duration_pair"):
        average, _, maximum = value.partition("/")
        component: SortKind = (
            "duration" if kind == "duration_pair" else "number"
        )
        return (
            _sort_part(average, component, descending),
            _sort_part(maximum, component, descending),
        )
    return (_sort_part(value, kind, descending),)


def _sorted_rows(
    rows: Sequence[Row],
    sort: tuple[int, SortKind, bool] | None,
) -> Sequence[Row]:
    if sort is None:
        return rows
    index, kind, descending = sort
    return sorted(
        rows,
        key=lambda row: _sort_key(row[index], kind, descending),
        reverse=descending,
    )


class TableView:
    """Keep the sort order when the dashboard replaces loaded rows."""

    def __init__(
        self,
        table: ttk.Treeview,
        status: ttk.Label,
        sorts: dict[str, SortKind],
        *,
        samples: dict[str, str],
        fit_to_data: tuple[str, ...],
        missing: str = "--",
    ) -> None:
        """Configure sort keys and minimum widths for each column."""
        self._table = table
        self._status = status
        self._columns: tuple[str, ...] = table["columns"]
        self._headings = [table.heading(key, "text") for key in self._columns]
        self._kinds: list[SortKind] = [
            sorts.get(key, "text") for key in self._columns
        ]
        self._fit_to_data = [self._columns.index(key) for key in fit_to_data]
        self._rows: Sequence[Row] = ()
        self._sort: tuple[int, SortKind, bool] | None = None

        style = ttk.Style(table)
        heading_font = font.Font(
            root=table,
            font=style.lookup("Treeview.Heading", "font") or "TkHeadingFont",
        )
        self._row_font = font.Font(
            root=table,
            font=style.lookup("Treeview", "font") or "TkDefaultFont",
        )
        self._base_widths = [
            max(
                heading_font.measure(f"{title} ▼"),
                self._row_font.measure(samples.get(key, missing)),
            )
            + _CELL_PADDING
            for key, title in zip(self._columns, self._headings, strict=True)
        ]
        self._minimum_widths = self._base_widths.copy()
        for index, key in enumerate(self._columns):
            table.heading(key, command=lambda i=index: self._sort_by(i))
        table.bind("<Configure>", self._fit_columns, add="+")
        self._fit_columns()

    def load(
        self,
        rows: Sequence[Row],
        period: tuple[str, str],
        *,
        row_ids: Sequence[str] | None = None,
    ) -> None:
        # Keep distinct IDs even when displayed rows look identical.
        """Replace rows while preserving the current sort order."""
        ids = row_ids if row_ids is not None else map(str, range(len(rows)))
        self._rows = [(*row, key) for row, key in zip(rows, ids, strict=True)]
        self._minimum_widths = self._base_widths.copy()
        for index in self._fit_to_data:
            values = {row[index] for row in rows}
            text_width = max(map(self._row_font.measure, values), default=0)
            self._minimum_widths[index] = max(
                self._minimum_widths[index], text_width + _CELL_PADDING
            )
        self._fit_columns()
        start, end = period
        self._status.configure(
            text=f"Showing {len(rows)} rows ({start} to {end})"
        )
        table = self._table
        if items := table.get_children():
            table.delete(*items)
        for row in _sorted_rows(self._rows, self._sort):
            table.insert("", "end", iid=row[-1], values=row[:-1])
        table.yview_moveto(0)

    def _fit_columns(self, _event: tk.Event | None = None) -> None:
        # Reserve space for the border so the last column fits.
        available = self._table.winfo_width() - 4
        extra, remainder = divmod(
            max(0, available - sum(self._minimum_widths)), len(self._columns)
        )
        for index, key in enumerate(self._columns):
            minimum = self._minimum_widths[index]
            self._table.column(
                key,
                minwidth=minimum,
                width=minimum + extra + (index < remainder),
                stretch=False,
            )

    def _sort_by(self, index: int) -> None:
        previous = self._sort
        descending = (
            previous is not None and previous[0] == index and not previous[2]
        )
        self._sort = (index, self._kinds[index], descending)
        arrow = "▼" if descending else "▲"
        for i, key in enumerate(self._columns):
            title = self._headings[i]
            self._table.heading(
                key, text=f"{title} {arrow}" if i == index else title
            )
        self._table.set_children(
            "", *(row[-1] for row in _sorted_rows(self._rows, self._sort))
        )
        self._table.yview_moveto(0)
