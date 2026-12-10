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

- Latest available VO₂ max value, measurement type, and date.
- Today's step count, with the date and timezone used.
- Sleep duration and sleep score for the most recent available sleep record, with its date.
- Most recent activity name, type, and local start date and time.

If a value is unavailable, the GUI shall display "Not available" rather than a zero or an outdated value presented as current.

## Implementation decisions and limitations

- The computer's local date and timezone determine "today".
- Data is kept in memory only and is cleared when the dashboard closes. A refresh succeeds only when all requested data has been retrieved; a failed refresh retains the previous complete snapshot and timestamp.
- Sleep is searched over the most recent 31 days. VO₂ max is the latest value attached to an activity, with that activity's type and date.
