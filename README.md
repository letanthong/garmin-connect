# Garmin workout workspace

Python 3.12+ workspace for downloading your own Garmin workout history. It uses Garmin's official Python client and the Personal API. A virtual environment is configured for this folder.

## Start here (PowerShell)

1. If your key is already saved in `.secrets/api-key`, skip to step 3. Otherwise, sign in to [Garmin Connect's Personal API Key settings](https://connect.garmin.com/app/settings/personalApiToken), create a key, and copy it when Garmin displays it.
2. In a terminal in this folder, enter the key at the hidden prompt:

   ```powershell
   .\.venv\Scripts\garmin-workouts.exe auth
   .\.venv\Scripts\garmin-workouts.exe check
   ```

3. Download ten recent activity summaries as a first check. The command automatically reads the saved key; no key prompt or `--key-file` option is needed:

   ```powershell
   .\.venv\Scripts\garmin-workouts.exe pull --max-activities 10
   ```

4. Download a date range, including details, workout definitions and original activity files:

   ```powershell
   .\.venv\Scripts\garmin-workouts.exe pull --start-date 2026-01-01 --end-date 2026-11-07 --details --workouts --files
   ```

Omit the date range and maximum to pull your entire history. Filter a sport with `--activity-type running` (or `cycling`, `swimming`, etc.). Use `--help` or `pull --help` for options. Activation is optional; these commands work without changing PowerShell execution policy.

## Dashboard

Run `.\.venv\Scripts\garmin-workouts.exe gui` and select **Update**. The dashboard uses the same key discovery as the CLI. It fetches steps for the computer's current local date first and shows them while the rest of the refresh runs. If a later request fails, the other values stay at their last successful refresh. Sleep is searched over the last 31 days. VO₂ max is the most recent value attached to an activity, so finding it can require reading activity history.

**Today's activities** lists all activities that started on the current local date, newest first. Each entry shows its start time, distance, duration, calories burned, and average heart rate when available. Scroll within **Summary** on days with several activities.

**Weekly totals** shows distance in kilometres (km), duration in `HH:mm`, and calories burned in kcal from Monday through today. It includes all running types, indoor and outdoor cycling, and weight training.

The **Activities** tab defaults to all activities from Monday through today, including multisport legs, with local start time, name, duration, distance in km, heart rate, and calories burned in kcal. Heart rate, pace, and speed show the average first, followed by the maximum heart rate or fastest pace or speed. Pace uses minutes and seconds per kilometre (for example `05:23/03:42`), and speed uses km/h (for example `26.10/31.50`). Missing cells show `--`. Partially available pairs show the value that exists, for example `128/--`.

Choose a **Start date** and **End date** with the **Calendar** buttons or enter them as `YYYY-MM-DD`. Select **Load** to retrieve all activities in that range, including both dates. Clear both fields and select **Load** to return to the current week.

The **Sleep** tab defaults to Monday through today. Choose a **Start date** and **End date** with the **Calendar** buttons or enter them as `YYYY-MM-DD`, then select **Load**. Clear both fields and click **Load** to return to the current week. The table shows local start and end times, total sleep duration, time spent in deep sleep, light sleep, REM, and awake, and daily resting heart rate in bpm. Missing values appear as `--`.

The sleep chart shows each day on the horizontal axis and local clock time on the left. Each bar starts at the recorded bedtime and ends at the recorded wake time. The colors show Garmin's total durations for deep sleep, light sleep, REM, and awake time in illustrative order. The chart below it shows daily resting and highest heart rates on the same bpm scale. Select a day in either chart to see its recorded values. Both charts default to the current month. When you select dates and click **Load**, they show the selected range, up to 30 days including the start date. The table shows the full selected range.

In **Activities** and **Sleep**, click any column heading to sort. Click it again to reverse the order. Each tab keeps its own sort order when you reload data.

The **Mileage** tab shows activity count, duration, distance in km, and calories burned in kcal for running, cycling, and weight training. It shows the current week, current month, and current year through today, plus the previous complete calendar year. Choose dates with the **Calendar** buttons or enter them as `YYYY-MM-DD`, then select **Load** to append a custom section at the bottom of the list. **Update** refreshes every loaded range in place. Clear both fields and select **Load** to return to the default sections.

The Mileage tab has separate charts for running, cycling, and weight training, covering Monday through today. Running and cycling show cumulative distance in km on the left and duration in `HH:mm` on the right. Cycling combines indoor and outdoor rides. The weight training chart shows cumulative duration on the right axis. Click a day on any of these charts or use the arrow keys when the chart has focus to see the totals through that day.

The **Weekly activity duration** chart stacks the time spent running, cycling, swimming, and weight training on an `HH:mm` axis. It defaults to 52 Monday–Sunday weeks, including the current week through today. Select dates and click **Load** to chart that range. For longer selections, the chart shows the latest 52 weeks through the selected end date. Select a bar to see its date range, total duration, and time for each sport.

## Outputs

| Path | Content |
| --- | --- |
| `data/activities.json` | Unmodified list of activity summaries for the latest query |
| `data/activities.csv` | Selected measurements with units in column names |
| `data/details/ID.json` | Full activity summary when `--details` is used |
| `data/workouts/ID.json` | Associated workout definitions when `--workouts` is used; can be an empty array |
| `data/files/ID.zip` | Original activity archive when `--files` is used; kept as ZIP without extraction |

Each pull **replaces** `activities.json` and `activities.csv` with that query's results, including an empty result. Use `--output data/another-export` to keep separate query exports. Per-activity files are retained and skipped on subsequent runs; add `--force` to fetch updated versions. A failed optional download exits with an error; rerunning resumes by skipping completed files. Writes replace files atomically.

The CSV uses metres, seconds, beats per minute, watts, and kilocalories. The heart rate, power, and calories columns are `averageHR_bpm`, `maxHR_bpm`, `avgPower_W`, and `calories_kcal`. It preserves both the local and GMT timestamps without inventing a timezone offset. Text that could be interpreted as a spreadsheet formula is escaped in CSV. JSON retains Garmin's original values and units. Multisport child activities are included, so avoid adding parent and child distances together when analyzing totals. Offset pagination is not a snapshot; avoid syncing or deleting activities during a large export.

## Credentials

`auth` validates your key and saves it to `.secrets/api-key`. Alternatively, paste only your API key into the local `.secrets/api-key` file, save it, and run `.\.venv\Scripts\garmin-workouts.exe check`. No quotes, variable name, or `ApiKey` prefix are needed. Bearer tokens are cached in `.secrets/bearer-token.json`. These are plaintext local credential files; keep the folder private. `.secrets/`, `.env*`, downloaded `data/`, and `.venv/` are excluded from Git. Custom key/output locations need their own exclusions if you choose paths outside these folders. Do not paste your API key into chat.

Key discovery: explicit `--key-file PATH`, then `GARMIN_PERSONAL_API_KEY`, then this workspace's saved key, then the official client's default key file. Global options go before the command:

```powershell
.\.venv\Scripts\garmin-workouts.exe --key-file C:\private\garmin-key check
.\.venv\Scripts\garmin-workouts.exe --refresh-token check
```

The SDK renews tokens when expired or nearing expiry. For an early HTTP 401, use `--refresh-token`; replace an expired/revoked API key by running `auth` again. GET requests retry transient errors and rate limiting up to three times. All requests have a default 30-second timeout. The server defaults to Garmin's global endpoint; `GARMIN_PERSONAL_API_BASE_URL` also accepts the official `.cn` endpoint for a China-region account.

## Python usage

```python
from pathlib import Path
from garmin_workouts.cli import authenticated_client, discover_key
from garmin_workouts.export import iter_activities, pull

with authenticated_client(discover_key(None), timeout=30) as client:
    activities = list(iter_activities(client, start_date="2026-01-01"))
    # The official SDK is also available directly:
    # details = client.get_activity(activities[0]["activityId"])
    # sleep = client.get_daily_sleep("2026-11-06")
    pull(client, Path("data/python-export"), max_activities=10, files=True)
```

For more datasets, the official SDK's `gc-personal` command is installed in `.venv/Scripts`. Its credential defaults differ: pass `--api-key-file .secrets/api-key --bearer-token-cache-file .secrets/bearer-token.json` before its command to reuse this workspace's files.

## Recreate or develop

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.lock
.\.venv\Scripts\python.exe -m pip install --no-deps --no-build-isolation -e .
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check .
```

For a fresh dependency resolution instead of the tested lock, install with `python -m pip install -e ".[dev]"` inside the virtual environment. VS Code workspace settings select `.venv` and provide tasks for tests and linting.

On Windows, run the build script from the repository root after setting up `.venv` as shown above. The wheel and source archive are written to `dist`.

```powershell
.\build.bat
```

When using the installed wheel, run `garmin-workouts` from the directory where you want `.secrets` and `data` stored. Run it from this workspace to reuse its saved key and exports.

API review and primary sources: [docs/api-review.md](docs/api-review.md). Offline tests cover pagination, exports, resume behavior, credentials and error handling. Live account access requires your key and has not been verified during initial setup.
