"""Test command-line arguments, key discovery, and error handling."""

from unittest.mock import MagicMock

import pytest
import requests
from garmin_personal_api import HttpError

from garmin_workouts import cli


def test_invalid_date_range_is_rejected_before_authentication(monkeypatch):
    monkeypatch.setattr(
        cli, "discover_key", lambda _: pytest.fail("Must validate first")
    )
    with pytest.raises(SystemExit) as error:
        cli.main(
            ["pull", "--start-date", "2026-11-07", "--end-date", "2026-01-01"]
        )
    assert error.value.code == 2


@pytest.mark.parametrize(
    "options",
    [
        ["pull", "--max-activities", "0"],
        ["pull", "--page-size", "-1"],
        ["pull", "--start-date", "2026-02-30"],
        ["pull", "--start-date", "20260101"],
        ["--timeout", "nan", "check"],
        ["--timeout", "0", "check"],
    ],
)
def test_invalid_options(options):
    with pytest.raises(SystemExit) as error:
        cli.main(options)
    assert error.value.code == 2


def test_non_garmin_server_is_rejected(monkeypatch):
    monkeypatch.setenv(
        "GARMIN_PERSONAL_API_BASE_URL", "https://example.invalid"
    )
    with pytest.raises(SystemExit):
        cli.main(["check"])


def test_auth_stores_key_only_after_success(monkeypatch, tmp_path, capsys):
    key_path = tmp_path / "key"
    monkeypatch.setattr(cli, "KEY_FILE", key_path)
    monkeypatch.setattr(cli.getpass, "getpass", lambda _: "test-private-key")
    context = MagicMock()
    context.__enter__.return_value.search_activities.return_value = []
    monkeypatch.setattr(cli, "authenticated_client", lambda *args: context)
    assert cli.main(["auth"]) == 0
    assert key_path.read_text().strip() == "test-private-key"
    assert "test-private-key" not in capsys.readouterr().out


def test_http_error_does_not_print_response_body_or_save_key(
    monkeypatch, tmp_path, capsys
):
    key_path = tmp_path / "key"
    monkeypatch.setattr(cli, "KEY_FILE", key_path)
    monkeypatch.setattr(cli.getpass, "getpass", lambda _: "test-private-key")

    def fail(*args):
        raise HttpError(
            status_code=401,
            method="POST",
            url="https://example.invalid",
            response_text="sensitive-body",
        )

    monkeypatch.setattr(cli, "authenticated_client", fail)
    assert cli.main(["auth"]) == 1
    assert not key_path.exists()
    error = capsys.readouterr().err
    assert "401" in error
    assert "sensitive-body" not in error
    assert "test-private-key" not in error


def test_network_error_has_nonzero_exit(monkeypatch, capsys):
    monkeypatch.setattr(cli, "discover_key", lambda _: "fake-key")

    def fail(*args):
        raise requests.Timeout("sensitive request detail")

    monkeypatch.setattr(cli, "authenticated_client", fail)
    assert cli.main(["check"]) == 1
    assert "sensitive request detail" not in capsys.readouterr().err


def test_saved_key_discovery_and_environment_precedence(monkeypatch, tmp_path):
    key_path = tmp_path / "key"
    key_path.write_text("local-key")
    monkeypatch.setattr(cli, "KEY_FILE", key_path)
    monkeypatch.delenv("GARMIN_PERSONAL_API_KEY", raising=False)
    assert cli.discover_key(None) == "local-key"
    monkeypatch.setenv("GARMIN_PERSONAL_API_KEY", "environment-key")
    assert cli.discover_key(None) == "environment-key"
    assert cli.discover_key(key_path) == "local-key"


def test_pull_uses_saved_key_automatically(monkeypatch, tmp_path):
    key_path = tmp_path / "api-key"
    key_path.write_text("local-key")
    monkeypatch.setattr(cli, "KEY_FILE", key_path)
    monkeypatch.delenv("GARMIN_PERSONAL_API_KEY", raising=False)
    client = object()
    context = MagicMock()
    context.__enter__.return_value = client
    authenticate = MagicMock(return_value=context)
    download = MagicMock()
    monkeypatch.setattr(cli, "authenticated_client", authenticate)
    monkeypatch.setattr(cli, "pull", download)

    assert cli.main(["pull", "--max-activities", "1"]) == 0
    authenticate.assert_called_once_with("local-key", 30, False)
    assert download.call_args.args[0] is client
    assert download.call_args.kwargs["max_activities"] == 1
