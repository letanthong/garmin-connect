"""A calendar for selecting a local date in the desktop dashboard."""

from __future__ import annotations

import tkinter as tk
from calendar import day_abbr, month_name, monthrange
from collections.abc import Callable
from datetime import date
from tkinter import ttk


def open_calendar(
    anchor: ttk.Widget,
    initial: date,
    on_select: Callable[[date], None],
    *,
    title: str,
) -> None:
    """Show a modal calendar and pass the chosen date to on_select."""
    dialog = tk.Toplevel(anchor)
    dialog.withdraw()
    dialog.transient(anchor.winfo_toplevel())
    dialog.title(title)
    dialog.resizable(False, False)
    dialog.bind("<Escape>", lambda _event: dialog.destroy())

    panel = ttk.Frame(dialog, padding=10)
    panel.pack(fill="both", expand=True)
    navigation = ttk.Frame(panel)
    navigation.pack(fill="x", pady=(0, 8))
    days = ttk.Frame(panel)
    days.pack()
    for column, weekday in enumerate(day_abbr):
        ttk.Label(days, text=weekday, anchor="center").grid(
            row=0, column=column, sticky="ew"
        )

    current_month = initial.replace(day=1)
    year = tk.StringVar(dialog, value=str(initial.year))
    day_buttons: list[ttk.Button] = []

    def select(selected: date) -> None:
        dialog.destroy()
        on_select(selected)

    def show(selected_month: date) -> None:
        nonlocal current_month
        current_month = selected_month
        month.current(selected_month.month - 1)
        year.set(str(selected_month.year))
        for button in day_buttons:
            button.destroy()
        day_buttons.clear()

        first_weekday, day_count = monthrange(
            selected_month.year, selected_month.month
        )
        for day in range(1, day_count + 1):
            selected = selected_month.replace(day=day)
            row, column = divmod(first_weekday + day - 1, 7)
            button = ttk.Button(
                days,
                text=str(day),
                width=3,
                command=lambda d=selected: select(d),
            )
            button.grid(row=row + 1, column=column, padx=1, pady=1)
            day_buttons.append(button)

    def move_month(step: int) -> None:
        target_year, month_index = divmod(
            current_month.year * 12 + current_month.month - 1 + step, 12
        )
        if date.min.year <= target_year <= date.max.year:
            show(date(target_year, month_index + 1, 1))

    def read_selection(_event: tk.Event | None = None) -> None:
        try:
            selected_month = date(int(year.get()), month.current() + 1, 1)
        except ValueError:
            year.set(str(current_month.year))
            return
        if selected_month != current_month:
            show(selected_month)

    ttk.Button(
        navigation, text="Previous", command=lambda: move_month(-1)
    ).pack(side="left")
    month = ttk.Combobox(
        navigation, values=tuple(month_name)[1:], state="readonly", width=11
    )
    month.pack(side="left", padx=5)
    month.bind("<<ComboboxSelected>>", read_selection)
    year_entry = ttk.Spinbox(
        navigation,
        from_=date.min.year,
        to=date.max.year,
        width=5,
        textvariable=year,
        command=read_selection,
    )
    year_entry.pack(side="left", padx=(0, 5))
    year_entry.bind("<Return>", read_selection)
    year_entry.bind("<FocusOut>", read_selection)
    ttk.Button(navigation, text="Next", command=lambda: move_month(1)).pack(
        side="left"
    )
    ttk.Button(panel, text="Cancel", command=dialog.destroy).pack(
        anchor="e", pady=(8, 0)
    )

    show(current_month)
    dialog.update_idletasks()
    x = max(
        0,
        min(
            anchor.winfo_rootx(),
            dialog.winfo_screenwidth() - dialog.winfo_reqwidth(),
        ),
    )
    y = max(
        0,
        min(
            anchor.winfo_rooty() + anchor.winfo_height(),
            dialog.winfo_screenheight() - dialog.winfo_reqheight(),
        ),
    )
    dialog.geometry(f"+{x}+{y}")
    dialog.deiconify()
    dialog.wait_visibility()
    dialog.grab_set()
    month.focus_set()
