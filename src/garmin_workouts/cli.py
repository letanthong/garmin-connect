"""Command-line interface for Garmin authentication and downloads."""

from __future__ import annotations

import argparse
import getpass
import math
import os
import sys
from contextlib import contextmanager
from datetime import date
from pathlib import Path

import requests
from garmin_personal_api import (
    GarminPersonalApiClient,
    GarminPersonalApiError,
    HttpError,
    PersonalApiAuthenticator,
    resolve_api_key,
)
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .export import atomic_write, pull

SOURCE_ROOT = Path(__file__).resolve().parents[2]
ROOT = (
    SOURCE_ROOT
    if (SOURCE_ROOT / "src" / "garmin_workouts").is_dir()
    else Path.cwd()
)
KEY_FILE = ROOT / ".secrets" / "api-key"
TOKEN_FILE = ROOT / ".secrets" / "bearer-token.json"


def iso_date(value: str) -> str:
    """Validate a command-line date in YYYY-MM-DD format."""
    try:
        parsed = date.fromisoformat(value)
        if parsed.isoformat() != value:
            raise ValueError
        return value
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            "Use a date in YYYY-MM-DD format"
        ) from exc


def positive_int(value: str) -> int:
    """Parse a positive integer command-line argument."""
    number = int(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("Must be greater than zero")
    return number


def positive_seconds(value: str) -> float:
    """Parse a finite, positive timeout in seconds."""
    number = float(value)
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError(
            "Must be a finite number greater than zero"
        )
    return number


def parser() -> argparse.ArgumentParser:
    """Build the argument parser for all Garmin commands."""
    root = argparse.ArgumentParser(
        description="Download your personal Garmin workout data"
    )
    root.add_argument(
        "--key-file", type=Path, help="Override key discovery with this file"
    )
    root.add_argument(
        "--timeout",
        type=positive_seconds,
        default=30,
        help="Request timeout (seconds)",
    )
    root.add_argument(
        "--refresh-token",
        action="store_true",
        help="Obtain a fresh bearer token",
    )
    commands = root.add_subparsers(dest="command", required=True)
    commands.add_parser(
        "auth",
        help="Enter an API key at a hidden prompt, validate and save it",
    )
    commands.add_parser(
        "check",
        help="Check credentials and activity access without printing data",
    )
    commands.add_parser("gui", help="Open the Garmin dashboard")
    download = commands.add_parser(
        "pull", help="Export activity summaries to JSON and CSV"
    )
    download.add_argument("--start-date", type=iso_date)
    download.add_argument("--end-date", type=iso_date)
    download.add_argument(
        "--activity-type", help="Parent type, e.g. running, cycling, swimming"
    )
    download.add_argument("--page-size", type=positive_int, default=50)
    download.add_argument(
        "--max-activities",
        type=positive_int,
        help="Stop after this many activities",
    )
    download.add_argument("--output", type=Path, default=ROOT / "data")
    download.add_argument(
        "--details",
        action="store_true",
        help="Also save each activity's full summary",
    )
    download.add_argument(
        "--workouts",
        action="store_true",
        help="Also save associated workout definitions",
    )
    download.add_argument(
        "--files", action="store_true", help="Also save original activity ZIPs"
    )
    download.add_argument(
        "--force",
        action="store_true",
        help="Replace existing per-activity downloads",
    )
    return root


def session() -> requests.Session:
    """Create an HTTPS session that retries transient GET failures."""
    connection = requests.Session()
    retries = Retry(
        total=3,
        backoff_factor=1,
        allowed_methods=frozenset({"GET"}),
        status_forcelist=(429, 500, 502, 503, 504),
        raise_on_status=False,
    )
    connection.mount("https://", HTTPAdapter(max_retries=retries))
    return connection


def discover_key(key_file: Path | None) -> str:
    """Resolve the API key, preferring an explicitly supplied file."""
    if key_file is not None:
        return resolve_api_key(key_file=key_file)
    if "GARMIN_PERSONAL_API_KEY" in os.environ:
        return resolve_api_key()
    if KEY_FILE.exists():
        return resolve_api_key(key_file=KEY_FILE)
    try:
        return resolve_api_key()
    except GarminPersonalApiError as exc:
        raise GarminPersonalApiError(
            "No API key found. Run: garmin-workouts auth"
        ) from exc


@contextmanager
def authenticated_client(key: str, timeout: float, refresh: bool = False):
    """Yield a Garmin client and close it when the caller finishes."""
    with PersonalApiAuthenticator(
        timeout=timeout, session=session(), bearer_token_cache_file=TOKEN_FILE
    ) as authenticator:
        token = authenticator.obtain_token(key, force_refresh=refresh)
    with GarminPersonalApiClient(
        token.access_token, timeout=timeout, session=session()
    ) as client:
        yield client


def main(argv: list[str] | None = None) -> int:
    """Run the requested command and return its exit status."""
    arguments = parser()
    args = arguments.parse_args(argv)
    if args.command == "pull" and args.start_date and args.end_date:
        if args.start_date > args.end_date:
            arguments.error("--start-date must be on or before --end-date")
    base_url = os.environ.get(
        "GARMIN_PERSONAL_API_BASE_URL",
        "https://personal.connectapi.garmin.com",
    )
    if base_url.rstrip("/") not in {
        "https://personal.connectapi.garmin.com",
        "https://personal.connectapi.garmin.cn",
    }:
        arguments.error(
            "GARMIN_PERSONAL_API_BASE_URL must be an official "
            "Garmin Personal API server"
        )
    try:
        if args.command == "gui":
            from .dashboard import run_dashboard

            run_dashboard(args.key_file, args.timeout, args.refresh_token)
            return 0
        if args.command == "auth":
            key = getpass.getpass("Garmin Personal API key (hidden): ").strip()
            if not key:
                raise ValueError("API key cannot be empty")
        else:
            key = discover_key(args.key_file)
        with authenticated_client(
            key, args.timeout, args.refresh_token or args.command == "auth"
        ) as client:
            if args.command in {"auth", "check"}:
                result = client.search_activities(start=0, limit=1)
                if not isinstance(result, list):
                    raise ValueError(
                        "Unexpected activity response from Garmin"
                    )
                if args.command == "auth":
                    destination = args.key_file or KEY_FILE
                    atomic_write(destination, (key + "\n").encode())
                    print(
                        f"Key saved to {destination}. "
                        "Authentication and activity access verified."
                    )
                else:
                    print("Authentication and activity access verified.")
            else:
                pull(
                    client,
                    args.output,
                    start_date=args.start_date,
                    end_date=args.end_date,
                    activity_type=args.activity_type,
                    page_size=args.page_size,
                    max_activities=args.max_activities,
                    details=args.details,
                    workouts=args.workouts,
                    files=args.files,
                    force=args.force,
                )
        return 0
    except HttpError as exc:
        hints = {
            401: (
                "Use --refresh-token before the command; "
                "if it persists, replace your API key."
            ),
            403: (
                "Check this key's permissions and the activity's "
                "availability in Garmin Connect."
            ),
            404: "The key or requested activity may no longer exist.",
            429: (
                "Garmin is limiting requests. "
                "Wait and run the same command again."
            ),
        }
        print(
            f"Garmin returned HTTP {exc.status_code}. "
            + hints.get(
                exc.status_code,
                "Try again later; completed per-activity files can be reused.",
            ),
            file=sys.stderr,
        )
    except requests.RequestException:
        print(
            "Network request failed. Check your connection and try again.",
            file=sys.stderr,
        )
    except (GarminPersonalApiError, OSError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
    except (KeyboardInterrupt, EOFError):
        print(
            "Cancelled. Completed per-activity files can be reused.",
            file=sys.stderr,
        )
        return 130
    return 1
