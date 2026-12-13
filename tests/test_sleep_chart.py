"""Check the first layout of the Sleep tab in a real Tk notebook."""

import tkinter as tk
from datetime import date, datetime
from tkinter import ttk

import pytest

from garmin_workouts.sleep_chart import DailyHeartRate, SleepCharts, SleepNight


@pytest.fixture(scope="module")
def tk_root():
    try:
        window = tk.Tk()
    except tk.TclError as exc:
        if "display" not in str(exc).lower():
            raise
        pytest.skip(f"Tk display unavailable: {exc}")
    try:
        window.withdraw()
        yield window
    finally:
        window.destroy()


@pytest.fixture
def root(tk_root):
    window = tk.Toplevel(tk_root)
    try:
        window.withdraw()
        window.attributes("-alpha", 0)
        window.geometry("850x530")
        yield window
    finally:
        window.destroy()


@pytest.mark.parametrize("load_while_hidden", [True, False])
def test_sleep_charts_visible_on_first_visit(root, load_while_hidden):
    tabs = ttk.Notebook(root)
    tabs.pack(fill="both", expand=True)
    tabs.add(ttk.Frame(tabs), text="Summary")
    sleep = ttk.Frame(tabs)
    tabs.add(sleep, text="Sleep")
    # The hidden tab starts small enough to require a scrollbar.
    sleep.columnconfigure(0, weight=1, minsize=100)
    sleep.rowconfigure(0, weight=1, minsize=120)
    charts = SleepCharts(sleep)
    charts.grid(row=0, column=0, sticky="nsew")
    root.update_idletasks()
    root.deiconify()
    root.update()

    if not load_while_hidden:
        tabs.select(sleep)
        root.update()
    day = date(2026, 12, 12)
    night = SleepNight(
        datetime(2026, 12, 11, 23),
        datetime(2026, 12, 12, 7),
        28800,
        (3600, 18000, 7200, 0),
    )
    charts.load((day, day), {day: night}, {day: DailyHeartRate(57, 145)})
    root.update()
    if load_while_hidden:
        tabs.select(sleep)
        root.update()

    bars = charts._sleep._canvas
    heart = charts._heart_rate._canvas
    assert bars.winfo_viewable() and heart.winfo_viewable()
    assert bars.winfo_width() == heart.winfo_width() == charts.winfo_width()
    assert len(bars.find_withtag("sleep_window")) == 1
    assert len(heart.find_withtag("heart_rate_point")) == 2

    root.geometry("850x210")
    root.update()
    scrollbar = next(
        child
        for child in charts.winfo_children()
        if isinstance(child, ttk.Scrollbar)
    )
    assert scrollbar.winfo_viewable()
    root.geometry("850x530")
    root.update()
    assert not scrollbar.winfo_viewable()
    assert bars.winfo_viewable() and heart.winfo_viewable()
