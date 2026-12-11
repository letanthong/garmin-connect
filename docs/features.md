# Garmin dashboard requirements

## Purpose

Display a summary of the user's Garmin data in a desktop GUI.

## Actions

1. The GUI shall provide a "Refresh data" button at the top of the window.
2. While a refresh is in progress, the GUI shall show a progress indicator and prevent a second refresh from starting.
3. The GUI shall display the date and time of the last successful refresh. Before the first successful refresh, it shall display "Never".
4. If a refresh fails, the GUI shall show an understandable error and retain previously displayed values, marked with their last successful refresh time.

## Dashboard

The following read-only values shall appear below the action area:

- Latest available VO₂ max value and rating.
- Today's step count.
- Total sleep time, deep sleep, REM, light sleep, and awake time for the most recent available sleep record, with its local start and end timestamps.
- Most recent activity name, local start timestamp, distance, duration, calories burned, and average heart rate when available.
- Week-to-date running distance in kilometers and miles, with the Monday-through-today date range.

The Summary tab displays "Not available" for unavailable values.

## Activities

The **Activities** tab defaults to the 30 most recent activities by local start time, newest first. Each date field has a **Calendar** button and accepts dates typed as `YYYY-MM-DD`. **Load** retrieves all records whose local start dates are in the selected range, including both dates, or the 30 most recent activities when both fields are blank. **Refresh data** reuses the last successfully loaded range.

Each row shows the local start time, name, type, duration, distance in kilometers, heart rate, and calories burned in kcal. **Avg./max HR (bpm)** shows the average followed by the maximum, for example `128/171`. **Avg./max pace (min/km)** shows average and fastest pace in `mm:ss` for running, treadmill running, walking, and trail running. **Avg./max speed (km/h)** shows average and maximum speed for cycling and indoor cycling, and maximum speed for other activity types that do not show pace. Average values use Garmin's recorded average speed when available, with distance and duration as a fallback. The tab displays `NA` in the position of each unavailable value and shows a message when there are no activities.

## Sleep

The **Sleep** tab defaults to today and the previous 14 local calendar days, newest first. Each date field has a **Calendar** button and accepts dates typed as `YYYY-MM-DD`. **Load** retrieves both selected dates and every day between them, or the default period when both fields are blank. **Refresh data** reuses the last successfully loaded sleep range independently of the Activities range.

Each row shows the recorded start and end times, total sleep, deep sleep, light sleep, REM, and awake durations, and Garmin's daily resting heart rate in bpm. Days without a sleep record still appear and can show a resting heart rate when available.

## Implementation decisions and limitations

- The computer's local date and timezone determine "today".
- The Sleep and Activities tabs use `YYYY-MM-DD HH:mm` for timestamps and `HH:mm` for durations. Summary activity and refresh timestamps use `YYYY-MM-DD HH:mm:ss`.
- Data is kept in memory only and is cleared when the dashboard closes. A refresh succeeds only when all requested data has been retrieved; a failed refresh retains the previous complete snapshot and timestamp.
- The dashboard searches the most recent 31 days for the latest sleep summary. The Sleep tab uses the same data when the selected range fits that window. Longer sleep ranges are retrieved in batches of up to 31 days.
- VO₂ max uses the latest valid activity measurement. Ratings start at Poor below 40.5 and change to Fair at 40.5, Good at 44, Excellent at 48.3, and Superior at 54.
- Weekly mileage uses Garmin's running category and each activity's local start date. No runs means zero distance. If any run lacks a valid distance, the total is unavailable.
