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

- Latest available Garmin VO₂ max value in `mL/(kg·min)` and its rating on a 0–100 bar. Five equal-width bands use red for Poor, orange for Fair, green for Good, blue for Excellent, and purple for Superior. The bar labels each rating threshold and positions the marker proportionally within its band.
- A compact yearly VO₂ max line chart in the upper-right corner of Summary with the same five rating colors across the plot. The **Year** dropdown lists the current year first, followed by earlier years back to 2000. Changing the year reloads only the chart. **Update** keeps the selected year.
- Today's step count.
- Total sleep time, deep sleep, REM, light sleep, and awake time for the most recent available sleep record, with its local start and end timestamps.
- A 0–100% sleep stage bar for that same record. Percentages use the sum of the four recorded stage durations. Deep sleep is blue, light sleep is green, REM is purple, and awake time is striped light gray. The bar shows percentages when all four stage durations are available and their sum is positive.
- Weekly activity time in `HH:mm` and a stacked bar showing each category's share of that time. The bar covers Monday through today regardless of the Activities date range. Running is green, cycling is purple, swimming is blue, and weight training and other activities share the orange segment. Individual multisport legs count toward the total. If any included duration is unavailable, the total and its percentages are unavailable.
- All activities that started on the current local date, newest first. Each entry shows its name, local start timestamp, distance in km, duration, calories burned in kcal, and average heart rate in bpm when available.
- Week-to-date distance in km, duration, and calories burned in kcal for running, cycling, and weight training, with the Monday-through-today date range.

The Summary tab scrolls to accommodate long activity lists. It shows "No activities recorded today" when the day has no activities and "Not available" for unavailable measurements.

The VO₂ max chart plots the latest valid activity reading in each local calendar week. Week 0 covers the days before the first Monday. Week 52 includes any remaining days through December 31. The current year includes data through today. Dashed lines span weeks without readings. Click the chart or use the arrow keys to inspect a week.

## Activities

The **Activities** tab defaults to all activities from Monday through today by local start time, newest first. Each date field has a **Calendar** button and accepts dates typed as `YYYY-MM-DD`. **Load** retrieves all records whose local start dates are in the selected range, including both dates, or uses the current week when both fields are blank. **Update** reuses the last successfully loaded custom range or uses the current week.

Each row shows the local start time, name, duration, distance in km, heart rate, and calories burned in kcal. **HR (bpm)** shows the average followed by the maximum, for example `128/171`. **Pace (min/km)** shows average and fastest pace as minutes and seconds per kilometre for running, treadmill running, walking, and trail running. **Speed (km/h)** shows average and maximum speed for cycling and indoor cycling, and maximum speed for other activity types that do not show pace. Average values use Garmin's recorded average speed when available, with distance and duration as a fallback. The tab displays `--` for fully unavailable cells and for the missing half of a partial pair. It shows a message when there are no activities.

### Activity details

Select a row and click **Load details** to download its original activity archive in memory. The selection follows the activity ID through sorting, even when two rows look identical. Selecting another activity, reloading the table or clicking **Close details** hides the chart.

The horizontal axis shows elapsed time from the recording start. The red left axis shows recorded heart rate in bpm for any activity. The blue right axis shows running pace in `mm:ss/km`, cycling speed in `km/h` or swimming pace in `mm:ss/100m`. Faster paces appear higher. Click or drag on the plot to inspect values. The left and right arrow keys move one second at a time.

The dashboard reads FIT records and timestamped TCX or GPX trackpoints. It uses recorded speed or calculates it from changes in recorded distance and time. Pool swims can use pace per active length. Resting lengths and zero running or swimming speed leave gaps in pace. Missing readings show a dash. If there are no usable samples, the dashboard displays a message.

When GPS data is available, a map beside the chart fits the full route. Green marks the start, red marks the finish, and a dark marker follows the selected time. Click the track to select a recorded point. Drag to pan, use the mouse wheel or **+** and **−** to zoom, and select **Fit** to reset the view. Choose **Heart rate**, **Pace**, or **Speed** from the route dropdown to color the track by an available metric. Blue represents lower heart rates or slower movement and red represents higher heart rates or faster movement. Gray indicates missing readings. Activities without GPS show the full-width chart and a **No GPS data** message.

The **Streets** option loads only visible background tiles from [OpenStreetMap](https://www.openstreetmap.org/copyright). The provider can infer the approximate area from tile requests. The route and sensor readings stay local. The dashboard caches map images for at least seven days under `%LOCALAPPDATA%/garmin-workouts/osm` on Windows or `~/.cache/garmin-workouts/osm` elsewhere. The route remains usable if tiles fail to load or **Streets** is off.

## Sleep

The **Sleep** tab defaults to Monday through today in local calendar dates, newest first. Each date field has a **Calendar** button and accepts dates typed as `YYYY-MM-DD`. **Load** retrieves both selected dates and every day between them, or uses the current week when both fields are blank. **Update** reuses the last successfully loaded custom sleep range or uses the current week, independently of the Activities range.

Each row shows the recorded start and end times, total sleep, deep sleep, light sleep, REM, and awake durations, and Garmin's daily resting heart rate in bpm. The table displays `--` for missing values. Days without a sleep record still appear and can show a resting heart rate when available.

The sleep chart shows days on the horizontal axis, with local clock times on the left. Each bar spans the recorded sleep window, including overnight windows that cross midnight. It stacks the reported stage durations in illustrative order using the Summary colors. Stage bands scale to the clock window if their sum exceeds it, and unfilled space shows any remainder. Select a day to see total time asleep in `HH:mm` and the individual stage durations. Sleep records without usable start and end times show their totals without a clock-positioned bar. By default the chart shows the current calendar month, with data through today. A custom range uses both selected dates and displays at most its first 30 calendar days. The table displays the full range.

Choose **Month** to see a full calendar month. Past months are listed newest first back to January 2000. Click a night or use the arrow keys to inspect its sleep stages. Choose **This month** to return to the current month or **Custom** to revisit the first 30 days of the last loaded range. **Update** keeps the selection. Loading a new date range switches both charts to that range, and loading blank dates restores the current month.

The heart rate chart below the sleep chart stays on the current month or the first 30 days of the loaded date range when you change the sleep chart's month. It shows Garmin's daily resting and highest heart rates in bpm, including days without a sleep record. Each line breaks across missing readings. Select a day to see both recorded values.

Red dashed lines mark 23:00 and 07:00 on the local clock-time axis.

## Mileage

The **Mileage** tab shows Weekly (Monday through today), Monthly (the first of the month through today), Year to date (January 1 through today), and Annual (the previous complete calendar year). Each section shows one row each for running, cycling, and weight training, with activity count, total duration in `HH:mm`, distance in km, and calories burned in kcal.

The Mileage tab has separate charts for running, cycling, and weight training. The right axis shows cumulative duration in `HH:mm` for all three sports. Running and cycling also show cumulative distance in km on the left axis. Each chart uses the corresponding weekly records from Monday through today. Cycling includes indoor and outdoor rides. Select a day by clicking the chart or using the arrow keys when it has focus. The chart highlights the day and shows the totals through that day. Days without activities carry the previous totals forward. Each line stops at its last known total if its metric is missing. Custom date ranges leave the weekly charts in place.

The activity duration chart shows one stacked bar per calendar week on an `HH:mm` axis. Running is green, cycling is purple, swimming is blue, and weight training is orange. Each segment shows the total time spent in that sport during the week. Weeks without timed activities have an empty bar, and a week with an unavailable duration shows `--`. Select a week to see its dates, combined duration, and time for each sport.

The chart defaults to **Last 52 weeks**, with Monday–Sunday weeks and the current week through today. Choose a **Year** from 2000 through the current year to load every week from January 1 through December 31 or today, whichever comes first. Partial weeks include only activities within that year. Changing the year leaves the totals table and the three weekly charts unchanged.

**Load** updates the chart to the selected date range. For custom ranges longer than 52 calendar weeks, the chart shows the latest 52 through the selected end date. The totals table uses each full custom range. Choose **Custom** in the year selector to return to the latest loaded range. **Update** keeps the chart selection, and loading blank dates restores the default chart.

The date fields accept `YYYY-MM-DD` and can be filled from the **Calendar** buttons. **Load** totals activities by local start date, including both selected dates. Each successful load appends a custom section at the bottom of the list. **Update** updates the four defaults and all loaded custom sections in their original order. With both fields blank, **Load** refreshes the four default sections and clears the custom list.

## Implementation decisions and limitations

- Every Activities and Sleep heading sorts its column. Clicking the same heading again reverses the order. Missing values sort last in both directions. Paired measurements sort by the average first, then the maximum. Each tab keeps its sort order when its data is reloaded.
- The computer's local date and timezone determine "today".
- The dashboard targets a startup size of 1257 × 737 pixels at 96 DPI and fits within the Windows work area.
- Activities and Sleep fit their columns to the available width and measure the loaded activity names and dates. Mileage uses equal column widths. A horizontal scrollbar keeps every column reachable on narrow displays or when a name needs more room.
- The Sleep and Activities tabs use `YYYY-MM-DD HH:mm` for timestamps and `HH:mm` for durations. Summary activity and refresh timestamps use `YYYY-MM-DD HH:mm:ss`.
- Data is kept in memory and cleared when the dashboard closes. The last successful refresh time changes once all requested data has been retrieved.
- The dashboard searches the most recent 31 days for the latest sleep summary. The Sleep tab uses the same data when the selected range fits that window. Longer sleep ranges are retrieved in batches of up to 31 days.
- VO₂ max uses Garmin's latest valid activity measurement in `mL/(kg·min)`. Ratings start at Poor below 40.5 and change to Fair at 40.5, Good at 44, Excellent at 48.3, and Superior at 54.
- Summary weekly totals and the Mileage tab use Garmin's running and cycling categories, including subtypes and individual multisport legs. Weight training uses Garmin's strength training subtype. Categories without activities show zero totals. A metric is unavailable if any included activity lacks a valid value for it.
