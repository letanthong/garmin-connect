"""Exercise the installed official SDK against a fake HTTP transport."""

import base64
import json
import time

import requests

from garmin_workouts import cli


def test_plain_jwt_exchange_bearer_auth_and_cache(
    monkeypatch, tmp_path, capsys
):
    key_path = tmp_path / "key"
    monkeypatch.setattr(cli, "KEY_FILE", key_path)
    monkeypatch.setattr(cli, "TOKEN_FILE", tmp_path / "token.json")
    monkeypatch.setattr(cli.getpass, "getpass", lambda _: "synthetic-api-key")
    monkeypatch.delenv("GARMIN_PERSONAL_API_KEY", raising=False)
    monkeypatch.delenv("GARMIN_PERSONAL_API_BASE_URL", raising=False)
    payload = base64.urlsafe_b64encode(
        json.dumps({"exp": time.time() + 86400}).encode()
    )
    token = "header." + payload.decode().rstrip("=") + ".signature"
    requests_seen = []

    def send(self, request, **kwargs):
        requests_seen.append(request)
        response = requests.Response()
        response.status_code = 200
        response.request = request
        response.url = request.url
        if request.method == "POST":
            assert request.url.endswith("/personal-api-key/token")
            assert (
                request.headers["Authorization"] == "ApiKey synthetic-api-key"
            )
            response._content = token.encode()
            response.headers["Content-Type"] = "text/plain"
        else:
            assert request.headers["Authorization"] == "Bearer " + token
            assert (
                "/activitylist-service/activities/search/activities?"
                in request.url
            )
            response._content = b"[]"
            response.headers["Content-Type"] = "application/json"
        return response

    monkeypatch.setattr(requests.Session, "send", send)
    assert cli.main(["auth"]) == 0
    assert key_path.read_text().strip() == "synthetic-api-key"
    assert cli.main(["check"]) == 0
    assert [request.method for request in requests_seen] == [
        "POST",
        "GET",
        "GET",
    ]
    assert cli.main(["--refresh-token", "check"]) == 0
    assert [request.method for request in requests_seen][-2:] == [
        "POST",
        "GET",
    ]
    output = capsys.readouterr()
    assert token not in output.out + output.err
    assert "synthetic-api-key" not in output.out + output.err
