# Garmin workout workspace

View your Garmin Connect activities, sleep, mileage, and VO₂ max in a desktop dashboard. You can also export your workout history. The app uses Garmin's official Python client and Personal API.

## First-time setup on Windows

### 1. Get your Garmin Personal API key

1. Sign in to Garmin Connect in a browser with the account you use to sync your device.
2. Open [Personal API Key settings](https://connect.garmin.com/app/settings/personalApiToken) and select **Create Key**.
3. Review and accept the terms, choose an expiration period, and select **Create**.
4. **Copy the key before selecting Done.** Garmin displays it only once. Save it in a password manager so you can paste it when you connect the app.

You only need the Personal API key. The app exchanges it for a short-lived access token and renews the token automatically. See [Garmin's Personal API guide](https://developer.garmin.com/gc-developer-program/personal/personal-api/) for details.

### 2. Install the app

1. Install [Python for Windows](https://www.python.org/downloads/windows/) version 3.12 or newer with Tcl/Tk support.
2. If you don't have the project yet, open the [repository](https://github.com/letanthong/garmin-connect), select **Code** → **Download ZIP**, and extract the ZIP.
3. In File Explorer, open the folder containing `pyproject.toml`. Type `powershell` in the address bar and press **Enter**. Run all commands below from this folder.

Check that PowerShell finds Python 3.12 or newer.

```powershell
py -3 --version
```

Create a local virtual environment and install the app and its dependencies. If Windows doesn't recognize `py`, check `python --version` and use `python` in place of `py -3`.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
```

Include the final dot in the install command. It tells Python to install the project in this folder. The commands use the virtual environment directly, so you can leave PowerShell's execution policy unchanged.

### 3. Connect your Garmin account

For most accounts, no configuration file is needed. If you have a China-region account, set the [regional server](#credentials) first.

Run the following command and wait for the hidden prompt.

```powershell
.\.venv\Scripts\garmin-workouts.exe auth
```

Paste only the key from step 1 and press **Enter**. No characters appear as you paste. The app verifies access and saves the key to `.secrets/api-key`. Keep the `.secrets` folder private because it contains the key and cached token in plain text.

Confirm that the app can use the saved key.

```powershell
.\.venv\Scripts\garmin-workouts.exe check
```

You should see `Authentication and activity access verified.` If the key expires or you lose it, create a replacement in Garmin Connect and run `auth` again. See [Credentials](#credentials) for other configuration options.

### 4. Open the dashboard and load your data

```powershell
.\.venv\Scripts\garmin-workouts.exe gui
```

Select **Update** and wait for **Update complete.** Open **Activities** to see this week's workouts. To find an older workout, choose a date range and select **Load**. If a recent workout is missing, sync your device with Garmin Connect and select **Update** again.

**On later visits**, open PowerShell in the same folder, run the `gui` command above, and select **Update**. You can skip installation and authentication while your saved key is valid.

## First-time setup on macOS and Linux

The steps match the Windows setup. Only the commands and paths differ: the virtual environment keeps its programs in `.venv/bin` instead of `.venv\Scripts`, and the programs have no `.exe` extension.

### 1. Get your Garmin Personal API key

Follow [step 1 of the Windows setup](#1-get-your-garmin-personal-api-key).

### 2. Install Python with Tk support

The dashboard needs Python 3.12 or newer with Tcl/Tk.

- **macOS:** Use the installer from [python.org](https://www.python.org/downloads/macos/), which includes Tk. With [Homebrew](https://brew.sh), install Python and its matching Tk package, for example `brew install python@3.14 python-tk@3.14`.
- **Debian or Ubuntu:** `sudo apt install python3 python3-venv python3-tk`
- **Fedora:** `sudo dnf install python3 python3-tkinter`
- **Arch Linux:** `sudo pacman -S python tk`

Check the Python version and that Tk loads. If your system names Python differently, such as `python3.14`, use that name in place of `python3` here and in the next step.

```bash
python3 --version
python3 -c "import tkinter; print(tkinter.TkVersion)"
```

### 3. Install the app

Get the project with `git clone https://github.com/letanthong/garmin-connect.git` or download the ZIP from the [repository](https://github.com/letanthong/garmin-connect). Open a terminal in the folder containing `pyproject.toml` and run all commands below from this folder.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e .
```

### 4. Connect your Garmin account

For a China-region account, first run `export GARMIN_PERSONAL_API_BASE_URL="https://personal.connectapi.garmin.cn"` in each new terminal session. Then save your key at the hidden prompt and verify access.

```bash
.venv/bin/garmin-workouts auth
.venv/bin/garmin-workouts check
```

You should see `Authentication and activity access verified.`

### 5. Open the dashboard and load your data

```bash
.venv/bin/garmin-workouts gui
```

Select **Update** and wait for **Update complete.** On later visits, open a terminal in the same folder and run the `gui` command again.

The other commands in this README work the same way: replace `.\.venv\Scripts\garmin-workouts.exe` with `.venv/bin/garmin-workouts` and `.\.venv\Scripts\python.exe` with `.venv/bin/python`. `build.bat` is Windows-only. On macOS and Linux, build the wheel and source archive with the following command.

```bash
.venv/bin/python -c "from setuptools import build_meta; build_meta.build_sdist('dist'); build_meta.build_wheel('dist')"
```

## Dashboard

The dashboard fetches steps for the computer's current local date first and shows them while the rest of the refresh runs. If a later request fails, the other values stay at their last successful refresh. Sleep is searched over the last 31 days. VO₂ max is the most recent value attached to an activity, so finding it can require reading activity history.

In **Summary**, use **Year** to view weekly VO₂ max readings against the five rating bands. Click a week or use the arrow keys to see its latest reading. Dashed lines indicate gaps in the data.

**Today's activities** lists all activities that started on the current local date, newest first. Each entry shows its start time, distance, duration, calories burned, and average heart rate when available. Scroll within **Summary** on days with several activities.

**Weekly totals** shows distance in kilometres (km), duration in `HH:mm`, and calories burned in kcal from Monday through today. It includes all running types, indoor and outdoor cycling, and weight training.

The **Activities** tab defaults to all activities from Monday through today, including multisport legs, with local start time, name, duration, distance in km, heart rate, and calories burned in kcal. Heart rate, pace, and speed show the average first, followed by the maximum heart rate or fastest pace or speed. Pace uses minutes and seconds per kilometre (for example `05:23/03:42`), and speed uses km/h (for example `26.10/31.50`). Missing cells show `--`. Partially available pairs show the value that exists, for example `128/--`.

Choose a **Start date** and **End date** with the **Calendar** buttons or enter them as `YYYY-MM-DD`. Select **Load** to retrieve all activities in that range, including both dates. Clear both fields and select **Load** to return to the current week.

Select an activity and click **Load details** to chart its original recording below the table. Heart rate uses the red left axis. The blue right axis shows running pace (`mm:ss/km`), cycling speed (`km/h`), or swimming pace (`mm:ss/100m`). Click or drag on the chart to inspect a time, then use the arrow keys to move by one second. **Close details** restores the full table.

For GPS activities, the route appears to the right of the chart. Click the route to select a time, drag to pan, and use the mouse wheel or **+** and **−** to zoom. **Fit** restores the full route. Use the **Route** dropdown to color the track by heart rate, pace, or speed when recorded.

**Streets** starts on. The dashboard draws the route locally and requests background tiles from [OpenStreetMap](https://www.openstreetmap.org/copyright). Tile requests reveal the approximate area in view. Turn off **Streets** to stop further requests and show just the track. That choice lasts until you close the dashboard.

The **Sleep** tab defaults to Monday through today. Choose a **Start date** and **End date** with the **Calendar** buttons or enter them as `YYYY-MM-DD`, then select **Load**. Clear both fields and click **Load** to return to the current week. The table shows local start and end times, total sleep duration, time spent in deep sleep, light sleep, REM, and awake, and daily resting heart rate in bpm. Missing values appear as `--`.

The sleep chart shows each day on the horizontal axis and local clock time on the left. Each bar starts at the recorded bedtime and ends at the recorded wake time. The colors show Garmin's total durations for deep sleep, light sleep, REM, and awake time in illustrative order. The chart below it shows daily resting and highest heart rates on the same bpm scale. Select a day in either chart to see its recorded values. Both charts default to the current month. When you select dates and click **Load**, they show the selected range, up to 30 days including the start date. The table shows the full selected range.

In **Activities** and **Sleep**, click any column heading to sort. Click it again to reverse the order. Each tab keeps its own sort order when you reload data.

The **Mileage** tab shows activity count, duration, distance in km, and calories burned in kcal for running, cycling, and weight training. It shows the current week, current month, and current year through today, plus the previous complete calendar year. Choose dates with the **Calendar** buttons or enter them as `YYYY-MM-DD`, then select **Load** to append a custom section at the bottom of the list. **Update** refreshes every loaded range in place. Clear both fields and select **Load** to return to the default sections.

The Mileage tab has separate charts for running, cycling, and weight training, covering Monday through today. Running and cycling show cumulative distance in km on the left and duration in `HH:mm` on the right. Cycling combines indoor and outdoor rides. The weight training chart shows cumulative duration on the right axis. Click a day on any of these charts or use the arrow keys when the chart has focus to see the totals through that day.

The **Weekly activity duration** chart stacks the time spent running, cycling, swimming, and weight training on an `HH:mm` axis. It defaults to 52 Monday–Sunday weeks, including the current week through today. Select dates and click **Load** to chart that range. For longer selections, the chart shows the latest 52 weeks through the selected end date. Select a bar to see its date range, total duration, and time for each sport.

## Optional command-line exports

The dashboard works without an export. To download your ten most recent activity summaries, run the following command from the project folder.

```powershell
.\.venv\Scripts\garmin-workouts.exe pull --max-activities 10
```

To include details, workout definitions, and original activity files, adjust the dates in this example.

```powershell
.\.venv\Scripts\garmin-workouts.exe pull --start-date 2026-01-01 --end-date 2026-11-07 --details --workouts --files
```

Omit the date range and maximum to pull your entire history. Filter a sport with `--activity-type running` (or `cycling`, `swimming`, etc.). Use `--help` or `pull --help` for options.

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

The app uses Garmin's global server by default. **For China-region accounts only**, run this command in each new PowerShell session before using `auth`, `check`, `gui`, or `pull`.

```powershell
$env:GARMIN_PERSONAL_API_BASE_URL = "https://personal.connectapi.garmin.cn"
```

The app looks for a key in the following order.

1. A file specified with `--key-file PATH`.
2. The `GARMIN_PERSONAL_API_KEY` environment variable.
3. This project's `.secrets/api-key` file, created by `auth`.
4. The official Garmin client's default key file.

If you create the key file yourself, save just the key without quotes, a variable name, or an `ApiKey` prefix. The app caches the access token in `.secrets/bearer-token.json`. Keep both files private. Git ignores `.secrets/`, `.env*`, downloaded `data/`, and `.venv/`. Add your own exclusions if you store credentials or exports elsewhere in the repository.

To check a different key file, put `--key-file` before `check`.

```powershell
.\.venv\Scripts\garmin-workouts.exe --key-file C:\private\garmin-key check
```

If Garmin returns HTTP 401 while your key is still valid, request a fresh access token.

```powershell
.\.venv\Scripts\garmin-workouts.exe --refresh-token check
```

For an expired or revoked key, create a new key and run `auth` again. GET requests retry transient errors and rate limiting up to three times. All requests have a default 30-second timeout.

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
