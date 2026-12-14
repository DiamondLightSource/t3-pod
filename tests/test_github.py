"""Exercise the real Unix listener without credentials or GitHub writes."""

import argparse
import socket
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from t3_pod import github
from t3_pod.runtime import grant_directory, serving


def request(path: Path, target: str, method: str = "GET") -> bytes:
    body = b'{"title":"test"}' if method == "POST" else b""
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(3)
        client.connect(str(path))
        client.sendall(
            (
                f"{method} /{target} HTTP/1.1\r\nHost: attacker.invalid\r\n"
                "Authorization: untrusted\r\n"
                f"Content-Length: {len(body)}\r\n\r\n"
            ).encode()
            + body
        )
        with client.makefile("rb") as stream:
            return stream.read()


def test_grants(tmp_path: Path):
    parser = argparse.ArgumentParser()
    github.grant_options(parser)

    def manage(*args: str):
        github.manage(tmp_path, "session", parser.parse_args(args))

    folder = tmp_path / "session"
    path = tmp_path / "github"
    with (
        grant_directory(folder),
        github.GitHub(path, folder, {"api.github.com"}) as server,
        serving(server),
        patch.object(github, "credential", return_value="fixture-secret") as token,
        patch.object(github, "resolve", return_value=("1.1.1.1", 443)),
        patch("socket.create_connection"),
        patch("ssl.create_default_context") as tls,
        patch("http.client.HTTPSConnection") as conn,
    ):
        target = "default/repos/org/repo/issues"
        assert b"403" in request(path, target)
        with pytest.raises(ValueError):
            manage("ro", "--repo", "org/repo", "--default", "--write")
        manage("ro", "--repo", "org/repo", "--default")
        manage("edit", "--repo", "org/repo", "--write")
        assert all("fixture-secret" not in p.read_text() for p in folder.iterdir())
        token.reset_mock()
        for name, method in [
            (target, "POST"),
            ("edit/repos/org/other/issues", "POST"),
            ("edit/repos/org/repo/../other", "GET"),
            ("edit/repos/org/repo%2fissues", "GET"),
            ("edit/repos/org/repo/actions/secrets", "GET"),
            ("../repos/org/repo", "GET"),
            ("edit/org/repo.git/git-receive-pack", "POST"),
        ]:
            assert b"403" in request(path, name, method)
        token.assert_not_called()
        response = MagicMock()
        response.status = 201
        response.read.side_effect = [b"{}", b""]
        response.getheader.return_value = "application/json"
        conn.return_value.getresponse.return_value.__enter__.return_value = response
        reply = request(path, "edit/repos/org/repo/pulls", "POST")
        token.assert_called_once_with("edit")
        assert (
            tls.return_value.wrap_socket.call_args.kwargs["server_hostname"]
            == "api.github.com"
        )
        method, endpoint, body, headers = conn.return_value.request.call_args.args
        assert (method, endpoint, body) == (
            "POST",
            "/repos/org/repo/pulls",
            b'{"title":"test"}',
        )
        assert headers["Authorization"] == "Bearer fixture-secret"
        assert "Host" not in headers
        assert b"201" in reply and b"fixture-secret" not in reply
        response.status = 302
        assert b"502" in request(path, target)
        assert conn.return_value.request.call_count == 2
        manage("--remove", "edit")
        assert b"403" in request(path, "edit/repos/org/repo")
        manage("--clear")
        assert b"403" in request(path, target)
    assert not folder.exists()


@pytest.mark.parametrize("service", ["git-upload-pack", "git-receive-pack"])
def test_git(service: str):
    for method, suffix in [("GET", "info/refs?service=" + service), ("POST", service)]:
        path = "org/repo.git/" + suffix
        assert github.route(method, path, "org/repo", True) == (
            "github.com",
            "/" + path,
            service,
        )
        if service == "git-receive-pack":
            with pytest.raises(ValueError):
                github.route(method, path, "org/repo", False)
        else:
            assert github.route(method, path, "org/repo", False)[2] == service
