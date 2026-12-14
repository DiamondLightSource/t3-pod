"""Exercise the real Unix listener without credentials or GitHub writes."""

import argparse
import json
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
        manage("edit", "--repo", "org/repo", "--repo", "Org/second", "--write")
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
        reply = request(path, "edit/repos/org/second/pulls", "POST")
        token.assert_called_once_with("edit")
        assert (
            tls.return_value.wrap_socket.call_args.kwargs["server_hostname"]
            == "api.github.com"
        )
        method, endpoint, body, headers = conn.return_value.request.call_args.args
        assert (method, endpoint, body) == (
            "POST",
            "/repos/org/second/pulls",
            b'{"title":"test"}',
        )
        assert headers["Authorization"] == "Bearer fixture-secret"
        assert "Host" not in headers
        assert b"201" in reply and b"fixture-secret" not in reply
        response.status = 302
        assert b"502" in request(path, target)
        assert conn.return_value.request.call_count == 2
        manage("edit", "--repo", "org/repo", "--write")
        assert b"403" in request(path, "edit/repos/org/second/pulls", "POST")
        with pytest.raises(ValueError):
            manage("edit", "--repo", "org/repo", "--repo", "org/*", "--write")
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


@pytest.mark.parametrize(
    "url",
    [
        "git@github.com:org/repo",
        "https://github.com/org/repo.git/",
        "ssh://git@github.com/org/repo.git",
    ],
)
def test_launch_grant(tmp_path: Path, url: str):
    config = tmp_path / ".git" / "config"
    config.parent.mkdir()
    config.write_text(f'[remote "origin"]\nurl = {url}\n')
    state = tmp_path / "state"
    state.mkdir()
    assert github.launch_repo(tmp_path, state, True) is None
    assert github.launch_repo(tmp_path, state, False) == "org/repo"
    with (
        grant_directory(state / "first") as folder,
        patch.object(github, "credential", side_effect=ValueError) as token,
    ):
        github.grant_readonly(state, "first", "org/repo")
        token.assert_called_once_with("readonly")
        assert not list(folder.iterdir())
    assert github.launch_repo(tmp_path, state, True) is None
    with (
        grant_directory(state / "second") as folder,
        patch.object(github, "credential", return_value="fixture") as token,
    ):
        github.grant_readonly(state, "second", "org/repo")
        token.assert_called_once_with("readonly")
        assert json.loads((folder / "default.json").read_text()) == {
            "profile": "readonly",
            "repos": None,
            "write": False,
        }
    assert github.launch_repo(tmp_path, state, True) == "org/repo"
    config.write_text('[remote "origin"]\nurl = git@github.com:org/changed\n')
    assert github.launch_repo(tmp_path, state, True) is None
    assert github.launch_repo(tmp_path, state, False) == "org/changed"


@pytest.mark.parametrize(
    "url",
    [
        "https://github.com.evil.example/org/repo",
        "https://github.com/org/repo/../other",
        "git@github.com:org/repo\nurl = git@github.com:org/other",
        "https://token@github.com/org/repo",
    ],
)
def test_unrecognised_origin(tmp_path: Path, url: str):
    assert github.origin_repo(tmp_path) is None
    config = tmp_path / ".git" / "config"
    config.parent.mkdir()
    config.write_text(f'[remote "origin"]\nurl = {url}\n')
    assert github.origin_repo(tmp_path) is None


def test_keyring_verbs(capsys: pytest.CaptureFixture[str]):
    from t3_pod.cli import main

    with (
        patch("t3_pod.cli.podman") as engine,
        patch.object(github, "keyring", return_value="readonly") as store,
        patch("sys.stdin.isatty", return_value=True),
        patch("getpass.getpass", return_value="github_pat_fixture"),
        patch("http.client.HTTPSConnection") as conn,
    ):
        conn.return_value.getresponse.return_value.status = 401
        assert main(["gh-auth", "--add", "edit"]) == 1
        store.assert_not_called()
        conn.return_value.getresponse.return_value.status = 200
        assert main(["gh-auth", "--add", "edit", "--add", "edit"]) == 0
        assert store.call_count == 2
        store.assert_called_with("put", "edit", "github_pat_fixture")
        assert main(["gh-auth", "--status"]) == 0
        store.assert_called_with("status")
        assert main(["gh-auth", "--delete", "edit"]) == 0
        store.assert_called_with("delete", "edit")
        engine.assert_not_called()
        out, err = capsys.readouterr()
        assert "github_pat_fixture" not in out + err


def test_public_scope(tmp_path: Path):
    path = tmp_path / "github"
    with (
        grant_directory(tmp_path / "s") as folder,
        github.GitHub(path, folder, None) as server,
        serving(server),
        patch.object(github, "credential", return_value="fixture"),
        patch.object(github, "resolve", return_value=("1.1.1.1", 443)),
        patch("socket.create_connection"),
        patch("ssl.create_default_context"),
        patch("http.client.HTTPSConnection") as conn,
    ):
        github.grant_readonly(tmp_path, "s", "org/repo")
        response = conn.return_value.getresponse.return_value.__enter__.return_value
        response.status = 200
        response.getheader.return_value = "application/json"
        response.read.side_effect = [
            b'{"visibility":"private","private":true}',
            b'{"visibility":"public","private":false}',
            b"[]",
            b"",
            b"pack",
            b"",
        ]
        assert b"403" in request(path, "default/repos/other/secret/issues")
        assert conn.return_value.request.call_count == 1
        assert b"200" in request(path, "default/repos/other/public/issues")
        assert b"200" in request(
            path, "default/other/public.git/git-upload-pack", "POST"
        )
        assert "Authorization" not in conn.return_value.request.call_args.args[3]
        assert b"403" in request(
            path, "default/other/public.git/git-receive-pack", "POST"
        )
        assert b"403" in request(path, "default/repos/other/public/issues", "POST")
        assert conn.return_value.request.call_count == 4
