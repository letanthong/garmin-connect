"""Shared date range controls for dashboard charts."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Literal

type ChartWindow[T] = T | Literal["default", "custom"]
_CUSTOM_LABEL = "Custom"


class ChartHeading[T](ttk.Frame):
    """Fit the title, legend and date selector on narrow tabs."""

    def __init__(
        self,
        parent: ttk.Frame,
        title: str,
        default_label: str,
        label: str,
        choices: dict[str, T],
    ) -> None:
        """List calendar periods alongside the chart's default view."""
        super().__init__(parent)
        self.columnconfigure(1, weight=1)
        self.title = ttk.Label(self, text=title, font="TkHeadingFont")
        self.title.grid(row=0, column=0, sticky="w", padx=(0, 14))
        self.legend = ttk.Frame(self)
        self.legend.grid(row=0, column=1, sticky="w")
        self._label = ttk.Label(self, text=label)
        self._label.grid(row=0, column=2, padx=4)
        self._default_label = default_label
        self._choices = choices
        width = max(14, max(map(len, choices), default=0) + 2)
        self.selector = ttk.Combobox(self, state="readonly", width=width)
        self.select_date_range(has_custom=False)
        self.loaded_window = self.selector.get()
        self.selector.grid(row=0, column=3)
        self.bind("<Configure>", self._place_legend)
        self.title.bind("<Configure>", self._place_legend)

    def _place_legend(self, _event: tk.Event) -> None:
        widgets = (self.title, self.legend, self._label, self.selector)
        required = sum(widget.winfo_reqwidth() for widget in widgets) + 22
        if self.winfo_width() < required:
            self.legend.grid(row=1, column=0, columnspan=4)
        else:
            self.legend.grid(row=0, column=1, columnspan=1)

    @property
    def selected_window(self) -> ChartWindow[T]:
        """Return the chosen calendar period or date range mode."""
        value = self.selector.get()
        if value == self._default_label:
            return "default"
        if value == _CUSTOM_LABEL:
            return "custom"
        return self._choices[value]

    def select_date_range(self, *, has_custom: bool) -> None:
        """Follow the latest date range when it is loaded or cleared."""
        options = [self._default_label]
        if has_custom:
            options.append(_CUSTOM_LABEL)
        self.selector.configure(values=(*options, *self._choices))
        self.selector.current(len(options) - 1)
