# Garmin dashboard requirements

## Purpose

Display a summary of the user's Garmin data in a desktop GUI.

## Actions

1. The GUI shall provide an "Update" button at the top of the window.
2. While a refresh is in progress, the GUI shall show a progress indicator and prevent a second refresh from starting.
3. The GUI shall display the date and time of the last successful refresh. Before the first successful refresh, it shall display "Never".
4. **Update** shall display today's step count as soon as Garmin returns it. If a later request fails, the GUI shall keep the refreshed step count, keep the other values and the last full refresh time, and show an understandable error.

## Dashboard

The following read-only values shall appear below the action area:

- Latest available Garmin VO₂ max value in `mL/(kg·min)` and its rating.
- Today's step count.
- Total sleep time, deep sleep, REM, light sleep, and awake time for the most recent available sleep record, with its local start and end timestamps.
- All activities that started on the current local date, newest first. Each entry shows its name, local start timestamp, distance in km, duration, calories burned in kcal, and average heart rate in bpm when available.
- Week-to-date distance in km, duration, and calories burned in kcal for running, cycling, and weight training, with the Monday-through-today date range.

The Summary tab scrolls to accommodate long activity lists. It shows "No activities recorded today" when the day has no activities and "Not available" for unavailable measurements.

## Activities

The **Activities** tab defaults to all activities from Monday through today by local start time, newest first. Each date field has a **Calendar** button and accepts dates typed as `YYYY-MM-DD`. **Load** retrieves all records whose local start dates are in the selected range, including both dates, or uses the current week when both fields are blank. **Update** reuses the last successfully loaded custom range or uses the current week.

Each row shows the local start time, name, duration, distance in km, heart rate, and calories burned in kcal. **HR (bpm)** shows the average followed by the maximum, for example `128/171`. **Pace (min/km)** shows average and fastest pace as minutes and seconds per kilometre for running, treadmill running, walking, and trail running. **Speed (km/h)** shows average and maximum speed for cycling and indoor cycling, and maximum speed for other activity types that do not show pace. Average values use Garmin's recorded average speed when available, with distance and duration as a fallback. The tab displays `--` for fully unavailable cells and for the missing half of a partial pair. It shows a message when there are no activities.

## Sleep

The **Sleep** tab defaults to Monday through today in local calendar dates, newest first. Each date field has a **Calendar** button and accepts dates typed as `YYYY-MM-DD`. **Load** retrieves both selected dates and every day between them, or uses the current week when both fields are blank. **Update** reuses the last successfully loaded custom sleep range or uses the current week, independently of the Activities range.

Each row shows the recorded start and end times, total sleep, deep sleep, light sleep, REM, and awake durations, and Garmin's daily resting heart rate in bpm. Days without a sleep record still appear and can show a resting heart rate when available.

## Mileage

The **Mileage** tab shows Weekly (Monday through today), Monthly (the first of the month through today), Year to date (January 1 through today), and Annual (the previous complete calendar year). Each section shows one row each for running, cycling, and weight training, with activity count, total duration in `HH:mm`, distance in km, and calories burned in kcal.

The date fields accept `YYYY-MM-DD` and can be filled from the **Calendar** buttons. **Load** totals activities by local start date, including both selected dates. Each successful load appends a custom section at the bottom of the list. **Update** updates the four defaults and all loaded custom sections in their original order. With both fields blank, **Load** refreshes the four default sections and clears the custom list.

## Implementation decisions and limitations

- Every Activities and Sleep heading sorts its column. Clicking the same heading again reverses the order. Missing values sort last in both directions. Paired measurements sort by the average first, then the maximum. Each tab keeps its sort order when its data is reloaded.
- The computer's local date and timezone determine "today".
- The dashboard targets a startup size of 967 × 567 pixels at 96 DPI and fits within the Windows work area.
- Activities and Sleep fit their columns to the available width and measure the loaded activity names and dates. Mileage uses equal column widths. A horizontal scrollbar keeps every column reachable on narrow displays or when a name needs more room.
- The Sleep and Activities tabs use `YYYY-MM-DD HH:mm` for timestamps and `HH:mm` for durations. Summary activity and refresh timestamps use `YYYY-MM-DD HH:mm:ss`.
- Data is kept in memory and cleared when the dashboard closes. The last successful refresh time changes once all requested data has been retrieved.
- The dashboard searches the most recent 31 days for the latest sleep summary. The Sleep tab uses the same data when the selected range fits that window. Longer sleep ranges are retrieved in batches of up to 31 days.
- VO₂ max uses Garmin's latest valid activity measurement in `mL/(kg·min)`. Ratings start at Poor below 40.5 and change to Fair at 40.5, Good at 44, Excellent at 48.3, and Superior at 54.
- Summary weekly totals and the Mileage tab use Garmin's running and cycling categories, including subtypes and individual multisport legs. Weight training uses Garmin's strength training subtype. Categories without activities show zero totals. A metric is unavailable if any included activity lacks a valid value for it.
