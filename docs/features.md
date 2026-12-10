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

The **Activities** tab lists up to 30 activities by local start time, newest first. Each row shows the local start time, name, type, duration, distance in kilometers, average and maximum heart rate in bpm, calories burned in kcal, and maximum speed in km/h. The tab displays `NA` for unavailable values and shows a message when there are no activities.

## Sleep

The **Sleep** tab shows today and the previous 14 local calendar days, newest first. Each row shows the recorded start and end times plus total sleep, deep sleep, light sleep, REM, and awake durations. Days without a sleep record still appear with unavailable values.

## Implementation decisions and limitations

- The computer's local date and timezone determine "today".
- The Sleep and Activities tabs use `YYYY-MM-DD HH:mm` for timestamps and `HH:mm` for durations. Summary activity and refresh timestamps use `YYYY-MM-DD HH:mm:ss`.
- Data is kept in memory only and is cleared when the dashboard closes. A refresh succeeds only when all requested data has been retrieved; a failed refresh retains the previous complete snapshot and timestamp.
- The dashboard searches the most recent 31 days for the latest sleep summary and uses the same data for the 15-day tab.
- VO₂ max uses the latest valid activity measurement. Ratings start at Poor below 40.5 and change to Fair at 40.5, Good at 44, Excellent at 48.3, and Superior at 54.
- Weekly mileage uses Garmin's running category and each activity's local start date. No runs means zero distance. If any run lacks a valid distance, the total is unavailable.
