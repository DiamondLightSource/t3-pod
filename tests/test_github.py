"""Exercise the real Unix listener without credentials or GitHub writes."""

import argparse
import json
import socket
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from t3_pod import github, proxy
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
        github.GitHub(path, folder, proxy.Policy({"api.github.com"})) as server,
        serving(server),
        patch.object(github, "credential", return_value="fixture-secret") as token,
        patch.object(github, "resolve", return_value=("1.1.1.1", 443)),
        patch("socket.create_connection"),
        patch("ssl.create_default_context") as tls,
        patch("http.client.HTTPSConnection") as conn,
    ):
        target = "readonly/repos/org/repo/issues"
        assert b"403" in request(path, target)
        manage("readonly", "edit", "other-org")
        assert json.loads(request(path, "profiles").split(b"\r\n\r\n")[1]) == [
            "edit",
            "other-org",
            "readonly",
        ]
        assert all("fixture-secret" not in p.read_text() for p in folder.iterdir())
        token.reset_mock()
        for name, method in [
            (target, "POST"),
            ("inactive/repos/org/other/issues", "POST"),
            ("edit/repos/org/repo/../other", "GET"),
            ("edit/repos/org/repo%2fissues", "GET"),
            ("edit/repos/org/repo/actions/secrets", "GET"),
            ("../repos/org/repo", "GET"),
            ("edit/org/repo.git/git-receive-pack", "POST"),
        ]:
            assert b"403" in request(path, name, method)
        token.assert_not_called()
        server.policy.update("set", [])
        assert b"403" in request(path, target)
        token.assert_not_called()
        server.policy.update("reset", [])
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
        response.status = 404
        assert b"404" in request(path, "edit/repos/another-org/third/issues")
        assert (
            conn.return_value.request.call_args.args[1]
            == "/repos/another-org/third/issues"
        )
        token.assert_called_with("edit")
        manage("--remove", "edit")
        assert b"403" in request(path, "edit/repos/org/repo")
        manage("--clear")
        assert b"403" in request(path, target)
    assert not folder.exists()


@pytest.mark.parametrize("service", ["git-upload-pack", "git-receive-pack"])
def test_git(service: str):
    for method, suffix in [("GET", "info/refs?service=" + service), ("POST", service)]:
        path = "org/repo.git/" + suffix
        assert github.route(method, path, True) == (
            "github.com",
            "/" + path,
            service,
        )
        if service == "git-receive-pack":
            with pytest.raises(ValueError):
                github.route(method, path, False)
        else:
            assert github.route(method, path, False)[2] == service


def test_launch_grant(tmp_path: Path):
    with (
        grant_directory(tmp_path / "session") as folder,
        patch.object(github, "credential") as token,
    ):
        token.side_effect = ValueError
        github.grant_readonly(tmp_path, "session")
        assert not github.active_profiles(folder)
        token.side_effect = None
        github.grant_readonly(tmp_path, "session")
        assert github.active_profiles(folder) == ["readonly"]
        token.assert_called_with("readonly")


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


def test_batch_validation(tmp_path: Path):
    with patch.object(github, "credential", side_effect=["fixture", ValueError]):
        with pytest.raises(ValueError):
            github.grant(tmp_path, ["first", "missing"])
    assert not github.active_profiles(tmp_path)


def test_pr_snapshot(tmp_path: Path):
    sha = "a" * 40
    path = tmp_path / "github"
    with (
        grant_directory(tmp_path / "session") as folder,
        github.GitHub(path, folder, proxy.Policy({"api.github.com"})) as server,
        serving(server),
        patch.object(github, "credential", return_value="fixture-secret") as token,
        patch.object(github, "resolve", return_value=("1.1.1.1", 443)),
        patch("socket.create_connection"),
        patch("ssl.create_default_context"),
        patch("http.client.HTTPSConnection") as conn,
    ):
        github.grant_readonly(tmp_path, "session")
        token.reset_mock()
        prefix = "readonly/repos/org/repo/"
        for endpoint in [
            "pulls/1/reviews",
            "pulls/1/comments",
            "issues/1/comments",
            "pulls/1/merge",
            f"commits/{sha}/status",
            f"commits/{sha}/check-runs",
        ]:
            assert b"403" in request(path, prefix + endpoint, "POST")
        for endpoint in [
            "issues/1/reviews",
            "pulls/1/merge",
            "commits/main/status",
            f"commits/{sha}/../status",
            f"commits/{sha}/check-runs/1",
        ]:
            assert b"403" in request(path, prefix + endpoint)
        token.assert_not_called()

        response = conn.return_value.getresponse.return_value.__enter__.return_value
        response.status = 200
        response.getheader.return_value = "application/json"
        for endpoint, data in [
            ("pulls?state=open", [{"number": 1}]),
            ("pulls/1", {"head": {"sha": sha}}),
            ("pulls/1/reviews", [{"state": "APPROVED"}]),
            ("pulls/1/comments", [{"body": "inline"}]),
            ("issues/1/comments", [{"body": "discussion"}]),
            (
                f"commits/{sha}/check-runs?filter=all",
                {"check_runs": [{"status": "completed"}]},
            ),
            (f"commits/{sha}/status", {"state": "pending"}),
            (f"commits/{sha}/status", {"state": "success"}),
        ]:
            response.read.side_effect = [json.dumps(data).encode(), b""]
            reply = request(path, prefix + endpoint)
            assert json.loads(reply.split(b"\r\n\r\n")[1]) == data
            assert b"fixture-secret" not in reply
            token.assert_called_with("readonly")
            method, url, body, headers = conn.return_value.request.call_args.args
            assert (method, url, body) == ("GET", "/repos/org/repo/" + endpoint, None)
            assert headers["Authorization"] == "Bearer fixture-secret"


def test_withdraw_review_download(tmp_path: Path):
    """Interrupt a chunked response after the client receives its first chunk."""
    path = tmp_path / "github"
    policy = proxy.Policy({"api.github.com"})
    upstream, peer = socket.socketpair()
    with (
        upstream,
        peer,
        grant_directory(tmp_path / "grants") as folder,
        github.GitHub(path, folder, policy) as server,
        serving(server),
        patch.object(github, "credential", return_value="fixture"),
        patch.object(github, "resolve", return_value=("127.0.0.1", 1)),
        patch("socket.create_connection", return_value=upstream),
        patch("ssl.create_default_context") as tls,
        socket.socket(socket.AF_UNIX) as client,
    ):
        tls.return_value.wrap_socket.return_value = upstream
        (folder / "readonly.grant").touch()
        client.settimeout(3)
        peer.settimeout(3)
        client.connect(str(path))
        client.sendall(b"GET /readonly/repos/org/repo/pulls/1/reviews HTTP/1.0\r\n\r\n")
        assert b"GET /repos/org/repo/pulls/1/reviews " in peer.recv(4096)
        chunk = b"x" * 65536
        peer.sendall(
            b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n10000\r\n"
            + chunk
            + b"\r\n"
        )
        with client.makefile("rb") as response:
            assert b"200" in response.readline()
            while (header := response.readline()) != b"\r\n":
                assert header
            assert response.read(len(chunk)) == chunk
            policy.update("set", [])
            assert peer.recv(1) == b""
            assert response.read() == b""
