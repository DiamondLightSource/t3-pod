"""Exercise the real Unix listener without credentials or GitHub writes."""

import argparse
import hashlib
import http.client
import io
import json
import runpy
import socket
import ssl
import sys
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from t3_pod import forge, github, proxy, settings
from t3_pod.runtime import Workspace, grant_directory, serving


def request(
    path: Path,
    target: str,
    method: str = "GET",
    framing: str = "",
    *,
    body: bytes = b"",
    host: str = "127.0.0.1:8182",
) -> bytes:
    if method == "POST" and not body:
        body = b'{"title":"test"}'
    framing = framing or f"Content-Length: {len(body)}"
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(3)
        client.connect(str(path))
        client.sendall(
            (
                f"{method} /{target} HTTP/1.1\r\nHost: {host}\r\n"
                "Authorization: untrusted\r\n"
                f"{framing}\r\n\r\n"
            ).encode()
            + body
        )
        with client.makefile("rb") as stream:
            return stream.read()


@contextmanager
def write_broker(path: Path) -> Generator[tuple[MagicMock, MagicMock], None, None]:
    with (
        grant_directory(path.parent / "session") as folder,
        github.GitHub(path, folder, proxy.Policy({"api.github.com"})) as server,
        serving(server),
        patch.object(github, "credential", return_value="fixture-secret") as token,
        patch.object(forge, "resolve", return_value=("1.1.1.1", 443)),
        patch("socket.create_connection"),
        patch("ssl.create_default_context"),
        patch("http.client.HTTPSConnection") as conn,
    ):
        github.grant(folder, ["readonly", "edit"])
        token.reset_mock()
        yield token, conn


@pytest.mark.parametrize(
    "header", ["Origin: null", "Origin: https://x.example", "Sec-Fetch-Site: none"]
)
def test_browser_requests_are_refused(tmp_path: Path, header: str):
    """A page in T3's preview browser must not use a GitHub grant."""
    path = tmp_path / "github"
    framing = f"Content-Length: 16\r\n{header}"
    with write_broker(path) as (token, conn):
        target = "edit/repos/example/test/issues"
        assert b" 403 " in request(path, target, "POST", framing)
        token.assert_not_called()
        conn.assert_not_called()


@pytest.mark.parametrize(
    "host", ["[::ffff:127.0.0.1]:8182", "rebound.example:8182", "127.0.0.1.example:80"]
)
def test_other_host_names_are_refused(tmp_path: Path, host: str):
    """Chrome sends these GETs without Origin or Sec-Fetch headers."""
    path = tmp_path / "github"
    with write_broker(path) as (token, conn):
        target = "edit/repos/example/test/issues"
        assert b" 403 " in request(path, target, host=host)
        token.assert_not_called()
        conn.assert_not_called()


@pytest.mark.parametrize("resource", ["issues", "pulls"])
def test_edit(tmp_path: Path, resource: str):
    path = tmp_path / "github"
    endpoint = f"repos/org/repo/{resource}/42"
    target = "edit/" + endpoint
    body = json.dumps(
        {"title": "Updated", "body": "Details\n", "state": "closed"}
    ).encode()
    closes = [
        json.dumps({"state": "closed", "state_reason": reason}).encode()
        for reason in ("completed", "not_planned")
    ]
    with write_broker(path) as (token, conn):
        for denied in [
            "readonly/" + endpoint,
            "inactive/" + endpoint,
            target + "/comments",
            target + "?state=open",
            target + "/merge",
            "edit/repos/org/repo",
        ]:
            assert b"403" in request(path, denied, "PATCH", body=body)
            assert b"403" in request(path, denied, "PATCH", body=closes[0])
        for bad in [
            b"{}",
            b'{"state":"merged"}',
            b'{"state_reason":"completed"}',
            b'{"state":"open","state_reason":"completed"}',
            b'{"state":"closed","state_reason":"duplicate"}',
            b'{"state":"closed","state_reason":null}',
            b'{"state":"closed","state_reason":"completed","labels":"bug"}',
            b'{"title":null}',
            b'{"body":[]}',
            b'{"title":"ok","base":"main"}',
            b'{"labels":["new"]}',
        ]:
            assert b"400" in request(path, target, "PATCH", body=bad)
        edits = [body, b'{"state": "open"}', b'{"body": ""}']
        if resource == "issues":
            edits.extend(closes)
        else:
            for close in closes:
                assert b"400" in request(path, target, "PATCH", body=close)
        token.assert_not_called()
        response = conn.return_value.getresponse.return_value.__enter__.return_value
        response.status = 200
        response.getheader.return_value = "application/json"
        for payload in edits:
            response.read.side_effect = [payload, b""]
            assert payload in request(path, target, "PATCH", body=payload)
            token.assert_called_with("edit")
            assert conn.return_value.request.call_args.args[:3] == (
                "PATCH",
                "/" + endpoint,
                payload,
            )


def test_merge(tmp_path: Path):
    path = tmp_path / "github"
    endpoint = "repos/org/repo/pulls/42/merge"
    sha = "a" * 40
    body = json.dumps({"sha": sha, "merge_method": "squash"}).encode()
    with write_broker(path) as (token, conn):
        for target in [
            "readonly/" + endpoint,
            "inactive/" + endpoint,
            "edit/" + endpoint + "?sha=other",
            "edit/repos/org/repo/pulls/42/update-branch",
        ]:
            assert b"403" in request(path, target, "PUT", body=body)
        target = "edit/" + endpoint
        for bad in [
            b"",
            b"[]",
            b"{}",
            b'{"sha":123}',
            b'{"sha":"abc"}',
            body.replace(b"squash", b"other"),
            body[:-1] + b',"extra":true}',
        ]:
            assert b"400" in request(path, target, "PUT", body=bad)
        token.assert_not_called()
        response = conn.return_value.getresponse.return_value.__enter__.return_value
        response.status = 200
        response.getheader.return_value = "application/json"
        response.read.side_effect = [b'{"merged":true}', b""]
        assert b'{"merged":true}' in request(path, target, "PUT", body=body)
        token.assert_called_once_with("edit")
        assert conn.return_value.request.call_args.args[:3] == (
            "PUT",
            "/" + endpoint,
            body,
        )
        response.status = 409
        assert b"409" in request(
            path, target, "PUT", body=json.dumps({"sha": sha}).encode()
        )


def test_grants(tmp_path: Path):
    parser = argparse.ArgumentParser()
    github.grant_options(parser)

    space = Workspace.__new__(Workspace)
    space.state = tmp_path
    settings.save(space, settings.LaunchOptions(), [])

    def manage(*args: str):
        github.manage(space, "session", parser.parse_args(args))

    folder = tmp_path / "session"
    path = tmp_path / "github"
    with (
        grant_directory(folder),
        github.GitHub(path, folder, proxy.Policy({"api.github.com"})) as server,
        serving(server),
        patch.object(github, "credential", return_value="fixture-secret") as token,
        patch.object(forge, "resolve", return_value=("1.1.1.1", 443)),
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
        for framing, status in [
            ("Transfer-Encoding: chunked", b"411"),
            (f"Content-Length: {forge.LIMIT + 1}", b"413"),
        ]:
            error = request(path, "edit/org/repo.git/git-receive-pack", "POST", framing)
            assert status in error and b"32 MiB" in error
        token.assert_not_called()
        server.policy.update("set", [])
        assert b"403" in request(path, target)
        token.assert_not_called()
        server.policy.update("reset", [])
        token.side_effect = ValueError("sensitive details")
        error = request(path, target)
        assert b"503" in error and b"keyring" in error and b"sensitive" not in error
        token.side_effect = None
        token.reset_mock()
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
        response.status = 401
        server.policy.update("set", ["github.com", "api.github.com"])
        for url in (target, "edit/org/repo.git/info/refs?service=git-receive-pack"):
            error = request(path, url)
            assert b"403" in error and b"profile on the host" in error
            assert b"401" not in error and b"fixture-secret" not in error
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


def test_launch_grants(
    tmp_path: Path, host_config: Path, capsys: pytest.CaptureFixture[str]
):
    parser = argparse.ArgumentParser()
    github.grant_options(parser)
    host_config.write_text('gh-auth = ["readonly", "shared"]')
    one, two = Workspace.__new__(Workspace), Workspace.__new__(Workspace)
    for space, name in [(one, "one"), (two, "two")]:
        space.state = tmp_path / name
        (space.state / "session").mkdir(parents=True)
        settings.save(space, settings.LaunchOptions(), ["mounts"])

    def manage(space: Workspace, *args: str):
        github.manage(space, "session", parser.parse_args(args))

    def launch(space: Workspace, **flags: bool):
        return settings.resolve_launch(argparse.Namespace(**flags), space)

    with (
        patch.object(github, "credential", return_value="fixture-secret"),
        patch("sys.stdin.isatty", return_value=True),
        patch.object(github, "keyring", return_value="readonly\nshared\n"),
        patch("builtins.input", side_effect=["n", ""]) as ask,
    ):
        manage(one, "edit", "shared")
        manage(two, "edit")
        options = launch(one, strict=True)
        assert github.proposed(options, True, False) == ["readonly"]
        assert github.proposed(launch(one), True, False) == [
            "readonly",
            "shared",
            "edit",
        ]
        out = capsys.readouterr().out
        assert "fixture-secret" not in out
        assert out.count("readonly (automatic)") == 2
        assert out.count("edit (project)") == 2
        assert out.count("shared (global default, project)") == 2
        assert github.proposed(launch(one, no_gh_auth=True), True, True) == []
        assert github.proposed(launch(one), True, True) == options.gh_auth
        assert ask.call_count == 2
        manage(one, "--remove", "edit")
        assert "edit" not in launch(one).gh_auth
        assert "edit" in launch(two).gh_auth
        manage(one, "--clear")
        assert not github.active_profiles(one.state / "session")
        assert launch(one).gh_auth == ["readonly", "shared"]
        assert (settings.load(one) or {})["options"]["gh_auth"] == []
        assert (settings.load(one) or {})["approved"] == ["mounts"]


@pytest.mark.parametrize("tty, plain", [(True, False), (True, True), (False, False)])
def test_grant_block(
    tty: bool,
    plain: bool,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    if plain:
        monkeypatch.setenv("NO_COLOR", "1")
    else:
        monkeypatch.delenv("NO_COLOR", raising=False)
    options = settings.LaunchOptions(gh_auth=["sandboxes"])
    with (
        patch.object(github, "keyring", return_value="readonly"),
        patch("sys.stdin.isatty", return_value=True),
        patch("sys.stdout.isatty", return_value=tty),
        patch("builtins.input", return_value="n"),
    ):
        print("Writing manifest")
        assert github.proposed(options, True, False) == ["readonly"]
    out = capsys.readouterr().out
    if tty and not plain:
        assert "\033[1;36mt3-pod: GitHub access\033[0m" in out
        assert "\033[32mreadonly\033[0m \033[2m(automatic)\033[0m" in out
        assert "\033[33msandboxes\033[0m \033[2m(project)\033[0m" in out
        assert "\033[1;36mGrant these" in out and out.endswith("\033[0m")
        for code in ("1;36", "32", "33", "2", "0"):
            out = out.replace(f"\033[{code}m", "")
    assert out == (
        "Writing manifest\n\n\nt3-pod: GitHub access\n\n"
        "  readonly (automatic)\n  sandboxes (project)\n\n"
        "Grant these extra profiles for this session? [Y/n] "
    )


def test_automatic_readonly(capsys: pytest.CaptureFixture[str]):
    options = settings.LaunchOptions()
    with (
        patch.object(github, "keyring", return_value="readonly\n") as keyring,
        patch("sys.stdin.isatty", return_value=False),
    ):
        assert github.proposed(options, False, True) == []
        keyring.assert_not_called()
        assert github.proposed(options, True, False) == ["readonly"]
        assert github.proposed(options, True, True) == ["readonly"]
        keyring.assert_called_with("status")
        options.gh_auth = ["readonly", "edit"]
        assert github.proposed(options, True, False) == ["readonly"]
        keyring.return_value = "edit\n"
        assert github.proposed(options, True, False) == []
        options.gh_auth = ["readonly"]
        assert github.proposed(options, True, True) == []
        keyring.side_effect = ValueError("Keyring unavailable")
        capsys.readouterr()
        assert github.proposed(options, True, True) == []
        assert "readonly not granted. Keyring unavailable" in capsys.readouterr().out


def test_keyring_verbs(capsys: pytest.CaptureFixture[str]):
    from t3_pod.cli import main

    with (
        patch("t3_pod.cli.podman") as engine,
        patch.object(github, "keyring", return_value="readonly") as store,
        patch("sys.stdin.isatty", return_value=True),
        patch("getpass.getpass", return_value="github_pat_fixture") as secret,
        patch("http.client.HTTPSConnection") as conn,
    ):
        conn.return_value.getresponse.return_value.status = 401
        assert main(["gh-auth", "--add", "edit"]) == 1
        assert secret.call_args.args[0].startswith("\n\nt3-pod: ")
        store.assert_called_once_with("status")
        conn.return_value.getresponse.return_value.status = 200
        store.reset_mock()
        assert main(["gh-auth", "--add", "edit", "--add", "edit"]) == 0
        assert store.call_count == 2  # One listing and one save.
        store.assert_called_with("put", "edit", "github_pat_fixture")
        assert main(["gh-auth", "--saved"]) == 0
        store.assert_called_with("status")
        assert main(["gh-auth", "--delete", "edit"]) == 0
        store.assert_called_with("delete", "edit")
        engine.assert_not_called()
        out, err = capsys.readouterr()
        assert "github_pat_fixture" not in out + err


def test_confirm_replace(capsys: pytest.CaptureFixture[str]):
    from t3_pod.cli import main

    with (
        patch.object(github, "keyring", return_value="edit\nother\n") as store,
        patch.object(github, "add_profile") as add,
        patch("sys.stdin.isatty", return_value=True) as tty,
        patch("builtins.input") as answer,
    ):
        args = ["gh-auth", "--add", "new", "--add", "edit", "--add", "other"]
        for replies in (["n"], ["y", ""]):
            answer.side_effect = replies
            assert main(args) == 1
            out, err = capsys.readouterr()
            assert "t3-pod: edit is already saved. Replace its token? This" in out
            assert "Nothing changed." in err
        add.assert_not_called()
        answer.side_effect = ["y", "yes"]
        assert main(args) == 0
        assert [item.args[0] for item in add.call_args_list] == ["new", "edit", "other"]
        add.reset_mock()
        answer.reset_mock()
        tty.return_value = False
        assert main(args) == 1
        assert "interactive terminal" in capsys.readouterr().err
        tty.return_value = True
        store.side_effect = ValueError("Keyring unavailable")
        assert main(args) == 1
        assert "Keyring unavailable" in capsys.readouterr().err
        answer.assert_not_called()
        add.assert_not_called()


def test_add_and_grant(capsys: pytest.CaptureFixture[str]):
    from t3_pod.cli import main

    with (
        patch.object(github, "add_profile") as add,
        patch("t3_pod.cli.podman", return_value="false"),
    ):
        assert main(["gh-auth", "--add", "edit", "--grant"]) == 1
        add.assert_not_called()  # Podman is checked before the token is saved.
    with (
        patch("t3_pod.cli.podman", return_value="true"),
        patch("t3_pod.cli.Workspace") as workspace,
        patch.object(github, "keyring", return_value=""),
        patch.object(github, "add_profile") as add,
        patch("t3_pod.cli.manage") as manage,
    ):
        workspace.return_value.record.exists.return_value = False
        assert main(["gh-auth", "--add", "edit", "--grant"]) == 0
        add.assert_called_once_with("edit")
        manage.assert_not_called()
        assert "session: t3-pod gh-auth --grant edit\n" in capsys.readouterr().out
        main(["gh-auth", "--project", "/elsewhere", "--add", "edit", "--grant"])
        assert "gh-auth --project /elsewhere --grant edit" in capsys.readouterr().out
        workspace.return_value.record.exists.return_value = True
        assert main(["gh-auth", "--add", "edit", "--grant"]) == 0
        assert manage.call_args.args[2].profiles == ["edit"]
        assert main(["gh-auth", "--grant", "other"]) == 0
        assert manage.call_args.args[2].profiles == ["other"]
        for args in (
            ["--grant"],
            ["--list", "--grant"],
            ["--add", "a", "--grant", "b"],
        ):
            with pytest.raises(SystemExit):
                main(["gh-auth", *args])
        assert add.call_count == 3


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
        patch.object(forge, "resolve", return_value=("1.1.1.1", 443)),
        patch("socket.create_connection"),
        patch("ssl.create_default_context"),
        patch("http.client.HTTPSConnection") as conn,
    ):
        github.grant(folder, ["readonly"])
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
        patch.object(forge, "resolve", return_value=("127.0.0.1", 1)),
        patch("socket.create_connection", return_value=upstream),
        patch("ssl.create_default_context") as tls,
        socket.socket(socket.AF_UNIX) as client,
    ):
        tls.return_value.wrap_socket.return_value = upstream
        (folder / "readonly.grant").touch()
        client.settimeout(3)
        peer.settimeout(3)
        client.connect(str(path))
        client.sendall(
            b"GET /readonly/repos/org/repo/pulls/1/reviews HTTP/1.0\r\n"
            b"Host: 127.0.0.1:8182\r\n\r\n"
        )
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


def test_certificate_failure(tmp_path: Path):
    path = tmp_path / "github"
    with (
        grant_directory(tmp_path / "session") as folder,
        github.GitHub(path, folder, proxy.Policy({"api.github.com"})) as server,
        serving(server),
        patch.object(github, "credential", return_value="fixture-secret"),
        patch.object(forge, "resolve", return_value=("1.1.1.1", 443)),
        patch("socket.create_connection"),
        patch("ssl.create_default_context") as tls,
    ):
        tls.return_value.wrap_socket.side_effect = ssl.SSLCertVerificationError(
            "unable to get local issuer certificate"
        )
        target = "readonly/repos/octocat/Hello-World"
        assert b"403" in request(path, target)
        github.grant(folder, ["readonly"])
        error = request(path, target)
        assert b"502" in error and b"CA certificates" in error
        assert b"403" not in error and b"fixture-secret" not in error
        server.policy.update("set", [])
        assert b"403" in request(path, target)


def test_order_and_help(capsys: pytest.CaptureFixture[str]):
    from t3_pod.cli import main

    with pytest.raises(SystemExit):
        main(["--project", ".", "gh-auth", "--list"])
    assert "put gh-auth before --project" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        main(["gh-auth", "--help"])
    assert "withdraw all grants" in capsys.readouterr().out


def test_keyring_transport():
    with patch("subprocess.run") as run:
        run.return_value.returncode = 0
        github.keyring("put", "edit", "fixture")
        args = run.call_args.args[0]
        assert args[:2] == ["/usr/bin/python3", "-I"]
        assert "fixture" not in args and run.call_args.kwargs["input"] == "fixture"
        run.return_value.returncode = 1
        run.return_value.stderr = "locked"
        with pytest.raises(ValueError, match="locked"):
            github.credential("edit")


def test_client(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    client = Path(github.__file__).parent / "image/gh-auth"
    gh = tmp_path / "gh"
    gh.symlink_to(client)
    endpoint = "repos/org/repo/issues"
    with (
        patch("http.client.HTTPConnection") as http,
        patch.object(sys, "argv", ["gh", "api", endpoint]),
    ):
        conn = http.return_value
        conn.getresponse.return_value.status = 200
        conn.getresponse.return_value.read.return_value = b"{}"
        runpy.run_path(str(gh))
        conn.request.assert_called_with("GET", "/readonly/" + endpoint, None)
        sys.argv = ["gh-auth", "edit", "gh", "api", endpoint, "-f", "title=test"]
        conn.getresponse.return_value.status = 503
        with pytest.raises(SystemExit, match="keyring"):
            runpy.run_path(str(client))
        conn.request.assert_called_with(
            "POST", "/edit/" + endpoint, b'{"title": "test"}'
        )
        conn.getresponse.return_value.status = 502
        with pytest.raises(SystemExit, match="CA certificates"):
            runpy.run_path(str(client))
        issue = endpoint + "/42"
        sys.argv = [
            "gh-auth",
            "edit",
            "gh",
            "api",
            issue,
            "-X",
            "PATCH",
            "-f",
            "state=closed",
        ]
        conn.getresponse.return_value.status = 200
        runpy.run_path(str(client))
        conn.request.assert_called_with(
            "PATCH", "/edit/" + issue, b'{"state": "closed"}'
        )
        sys.argv.extend(["-f", "state_reason=not_planned"])
        runpy.run_path(str(client))
        conn.request.assert_called_with(
            "PATCH",
            "/edit/" + issue,
            b'{"state": "closed", "state_reason": "not_planned"}',
        )
        sys.argv[-1] = "state_reason=duplicate"
        conn.getresponse.return_value.status = 400
        with pytest.raises(SystemExit, match="state_reason"):
            runpy.run_path(str(client))
        merge = "repos/org/repo/pulls/42/merge"
        sha = "a" * 40
        sys.argv = [
            "gh-auth",
            "edit",
            "gh",
            "api",
            merge,
            "-X",
            "PUT",
            "-f",
            f"sha={sha}",
        ]
        conn.getresponse.return_value.status = 409
        with pytest.raises(SystemExit, match="head changed"):
            runpy.run_path(str(client))
        conn.request.assert_called_with(
            "PUT", "/edit/" + merge, json.dumps({"sha": sha}).encode()
        )
        sys.argv = ["gh-auth", "--list"]
        conn.getresponse.return_value = io.BytesIO(b'["edit"]')
        with pytest.raises(SystemExit) as exit_info:
            runpy.run_path(str(client))
        assert exit_info.value.code == 0
        assert "edit" in capsys.readouterr().out
        sys.argv = ["gh-auth", "edit", "git", "push"]
        with (
            patch("os.execv", side_effect=SystemExit) as execute,
            pytest.raises(SystemExit),
        ):
            runpy.run_path(str(client))
        args = execute.call_args.args[1]
        assert "http.postBuffer=33554432" in args
        assert "url.http://127.0.0.1:8182/edit/.insteadOf=https://github.com/" in args


def test_client_names_the_missing_grant(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
):
    client = str(Path(github.__file__).parent / "image/gh-auth")
    gh = tmp_path / "gh"
    gh.symlink_to(client)
    monkeypatch.setenv("T3_POD_NAME", "builder2ibek")
    monkeypatch.setenv("T3_POD_PROJECT", "/work/builder2ibek")
    with patch("http.client.HTTPConnection") as http:
        conn = http.return_value
        conn.getresponse.return_value = io.BytesIO(b'["readonly"]')
        monkeypatch.setattr(sys, "argv", ["gh-auth", "--list"])
        with pytest.raises(SystemExit):
            runpy.run_path(client)
        out, err = capsys.readouterr()
        # Only profile names on stdout, for scripts.
        assert out == "readonly\n"
        assert err == (
            "Pod builder2ibek, launched from /work/builder2ibek\n"
            "Grant on the host: t3-pod gh-auth --pod builder2ibek --grant NAME\n"
        )
        conn.getresponse.return_value = io.BytesIO(b'["readonly"]')
        monkeypatch.setattr(sys, "argv", ["gh-auth", "edit", "git", "push"])
        with (
            patch("os.execv") as execute,
            pytest.raises(SystemExit, match="1"),
        ):
            runpy.run_path(client)
        execute.assert_not_called()
        assert capsys.readouterr().err == (
            "Profile edit is not granted to this pod.\n"
            "Grant on the host: t3-pod gh-auth --pod builder2ibek --grant edit\n"
        )
        # An API refusal checks the grants too.
        response = MagicMock(status=403)
        conn.getresponse.side_effect = [response, io.BytesIO(b"[]")]
        monkeypatch.setattr(sys, "argv", ["gh", "api", "repos/org/repo/issues"])
        with pytest.raises(SystemExit, match="HTTP 403"):
            runpy.run_path(str(gh))
        assert "--grant readonly" in capsys.readouterr().err


def test_secret_service(capsys: pytest.CaptureFixture[str]):
    from t3_pod import _keyring

    secret = MagicMock()
    secret.password_lookup_sync.return_value = "fixture"
    item = MagicMock()
    item.get_attributes.return_value = {"profile": "edit"}
    del secret.password_search_sync  # Missing from libsecret 0.18 on RHEL 8.
    search = secret.Service.get_sync.return_value.search_sync
    search.return_value = [item, item]
    with (
        patch.object(_keyring, "import_module", return_value=secret),
        patch.object(sys, "argv", ["bridge", "status", ""]),
        patch.object(sys, "stdin", io.StringIO("fixture")),
    ):
        _keyring.main()
        assert capsys.readouterr().out == "edit\n"
        sys.argv = ["bridge", "put", "edit"]
        _keyring.main()
        store = secret.password_store_sync.call_args.args
        assert store[1] == {"host": "github.com", "profile": "edit"}
        assert store[4] == "fixture"
        sys.argv = ["bridge", "get", "edit"]
        _keyring.main()
        assert capsys.readouterr().out == "fixture"
        with patch("sys.stdout.isatty", return_value=True), pytest.raises(SystemExit):
            _keyring.main()
        secret.password_lookup_sync.assert_called_once()
        sys.argv = ["bridge", "delete", "edit"]
        secret.password_clear_sync.return_value = False
        with pytest.raises(SystemExit, match="unlocked"):
            _keyring.main()


@pytest.mark.parametrize(
    "error, message",
    [
        (ImportError(), "python3-gobject"),
        (AttributeError("no search"), "unlocked .AttributeError: no search."),
    ],
)
def test_keyring_errors(error: Exception, message: str):
    from t3_pod import _keyring

    with (
        patch("importlib.import_module", side_effect=error),
        patch.object(sys, "argv", ["bridge", "status", ""]),
        pytest.raises(SystemExit, match=message),
    ):
        runpy.run_path(str(_keyring.__file__), run_name="__main__")


def test_review_ci_and_release(tmp_path: Path):
    path = tmp_path / "github"
    repo = "repos/org/repo/"
    sha = "b" * 40
    review = {"commit_id": sha, "event": "APPROVE"}
    changes = {**review, "event": "REQUEST_CHANGES", "body": "Please adjust"}
    inline = {
        "side": "LEFT",
        "commit_id": sha,
        "path": "hello",
        "line": "3",
        "body": "why?",
    }
    release = {"tag_name": "1.0b1", "prerelease": "true", "draft": "false"}
    with write_broker(path) as (token, conn):
        response = conn.return_value.getresponse.return_value.__enter__.return_value
        response.status = 201
        response.getheader.return_value = "application/json"
        for endpoint, fields, expected in [
            ("pulls/1/reviews", review, review),
            ("pulls/1/reviews", changes, changes),
            ("pulls/1/comments", inline, {**inline, "line": 3}),
            ("pulls/1/comments/2/replies", {"body": "reply"}, {"body": "reply"}),
            ("actions/runs/42/rerun", {}, {}),
            ("actions/runs/42/rerun-failed-jobs", {}, {}),
            ("actions/jobs/17/rerun", {}, {}),
            ("releases", release, {**release, "draft": False, "prerelease": True}),
        ]:
            target = repo + endpoint
            body = json.dumps(fields).encode()
            token.reset_mock()
            assert b"403" in request(path, "readonly/" + target, "POST", body=body)
            token.assert_not_called()
            response.read.side_effect = [b"{}", b""]
            assert b"201" in request(path, "edit/" + target, "POST", body=body)
            method, url, payload, _ = conn.return_value.request.call_args.args
            assert (method, url, json.loads(payload)) == (
                "POST",
                "/" + target,
                expected,
            )
        token.reset_mock()
        for endpoint, invalid in [
            ("pulls/1/reviews", {"event": "APPROVE"}),
            ("pulls/1/reviews", {**changes, "body": ""}),
            ("pulls/1/reviews", {**review, "event": "OTHER"}),
            ("pulls/1/comments", {**inline, "line": "-1"}),
            ("actions/runs/42/rerun", {"enable_debug_logging": "true"}),
            ("releases", {**release, "draft": "invalid"}),
        ]:
            assert b"400" in request(
                path,
                "edit/" + repo + endpoint,
                "POST",
                body=json.dumps(invalid).encode(),
            )
        token.assert_not_called()
    for endpoint in (
        "actions/runs?head_sha=" + sha,
        "actions/runs/42/jobs",
        "releases/tags/1.0b1",
    ):
        assert github.route("GET", repo + endpoint, False)[1] == "/" + repo + endpoint


def test_fixed_review_threads(tmp_path: Path):
    path = tmp_path / "github"
    target = "review-threads/PRRT_id/resolve"
    with write_broker(path) as (token, conn):
        assert b"403" in request(
            path, "readonly/repos/org/repo/pulls/5/threads?after=a%26b"
        )
        for url in ("readonly/" + target, "edit/graphql", "edit/" + target + "?other"):
            assert b"403" in request(path, url, "POST", body=b"{}")
        assert b"400" in request(
            path, "edit/" + target, "POST", body=b'{"query":"other"}'
        )
        token.assert_not_called()
        response = conn.return_value.getresponse.return_value.__enter__.return_value
        response.status = 200
        response.getheader.return_value = "application/json"
        for method, url, query, variables in [
            (
                "GET",
                "readonly/repos/org/repo/pulls/5/threads?after=a+b%3D%3D",
                github.THREADS,
                {"owner": "org", "repo": "repo", "number": 5, "after": "a+b=="},
            ),
            ("POST", "edit/" + target, github.RESOLVE, {"id": "PRRT_id"}),
        ]:
            response.read.side_effect = [b"{}", b""]
            assert b"200" in request(
                path, url, method, body=b"{}" if method == "POST" else b""
            )
            verb, endpoint, body, _ = conn.return_value.request.call_args.args
            assert (verb, endpoint) == ("POST", "/graphql")
            assert json.loads(body) == {"query": query, "variables": variables}


def test_client_empty_rerun_and_graphql_errors():
    client = Path(github.__file__).parent / "image/gh-auth"
    with (
        patch("http.client.HTTPConnection") as http,
        patch.object(
            sys,
            "argv",
            [
                "gh-auth",
                "edit",
                "gh",
                "api",
                "repos/o/r/actions/runs/1/rerun",
                "-X",
                "POST",
            ],
        ),
    ):
        response = http.return_value.getresponse.return_value
        response.status = 201
        response.read.return_value = b""
        runpy.run_path(str(client))
        sys.argv[4] = "repos/o/r/releases"
        with pytest.raises(SystemExit, match="Empty GitHub response"):
            runpy.run_path(str(client))
        sys.argv[4] = "repos/o/r/pulls/1/reviews"
        response.status = 400
        with pytest.raises(SystemExit, match="commit_id"):
            runpy.run_path(str(client))
        sys.argv[4] = "review-threads/PRRT_id/resolve"
        response.status = 200
        response.read.return_value = b'{"errors":[{"message":"denied"}]}'
        with pytest.raises(SystemExit, match="reported errors"):
            runpy.run_path(str(client))


@pytest.mark.parametrize(
    "token,scopes,message",
    [
        ("ghp_fixture", "", "public read access"),
        ("ghp_fixture", "public_repo", "allows writes"),
        ("ghp_fixture", "read:org", "additional scopes"),
        ("ghp_fixture", None, "cannot verify"),
        ("github_pat_fixture", "", "cannot verify"),
    ],
)
def test_share_prompt(
    token: str, scopes: str | None, message: str, capsys: pytest.CaptureFixture[str]
):
    with (
        patch.object(github, "keyring") as store,
        patch("sys.stdin.isatty", return_value=True),
        patch("getpass.getpass", return_value=token),
        patch("http.client.HTTPSConnection") as conn,
        patch("builtins.input", side_effect=["yes", ""]) as ask,
    ):
        response = conn.return_value.getresponse.return_value
        response.status = 200
        response.getheader.return_value = scopes
        github.add_profile("readonly")
        assert conn.return_value.request.call_args.args == ("GET", "/user")
        response.getheader.assert_called_once_with("X-OAuth-Scopes")
        store.assert_called_once_with("put-shared", "readonly", token)
        github.add_profile("readonly")
        store.assert_called_with("put", "readonly", token)
        response.status = 401
        with pytest.raises(ValueError, match="401"):
            github.add_profile("readonly")
        assert ask.call_count == store.call_count == 2
        out, err = capsys.readouterr()
        assert message in out and "private reads or writes" in out
        assert out.count("\n\nt3-pod: GitHub token sharing\n\n  Use") == 2
        assert out.count(".\n\nShare this PAT globally") == 2
        assert token not in out + err


def test_gh_unsupported_command(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    gh = tmp_path / "gh"
    gh.symlink_to(Path(github.__file__).parent / "image/gh-auth")
    for argv in (
        ["gh", "pr", "view", "97"],
        ["gh", "config", "get", "http_unix_socket"],
        ["gh-auth", "edit", "gh", "pr", "create"],
    ):
        with (
            patch.object(sys, "argv", argv),
            patch("http.client.HTTPConnection") as broker,
            pytest.raises(SystemExit) as exit,
        ):
            runpy.run_path(str(gh))
        broker.assert_not_called()
        # T3 takes this status and empty output to mean no setting.
        assert exit.value.code == 2
        out, err = capsys.readouterr()
        assert not out
        assert "gh api repos/" in err and "gh-auth --list" in err


def test_gh_discovery(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    gh = tmp_path / "gh"
    gh.symlink_to(Path(github.__file__).parent / "image/gh-auth")
    token = "github_pat_fixture"
    status = ["auth", "status", "--json", "hosts"]
    selected = ["auth", "token", "--hostname", "github.com", "--user"]

    def probe(args: list[str], success: bool = False):
        with (
            patch.object(sys, "argv", ["gh", *args]),
            pytest.raises(SystemExit) as exit,
        ):
            runpy.run_path(str(gh))
        out, err = capsys.readouterr()
        assert (exit.value.code == 0) == success
        assert token not in err + str(exit.value)
        if not success:
            assert not out
        return out

    with (
        patch("http.client.HTTPConnection") as broker,
        patch("http.client.HTTPSConnection") as https,
    ):
        assert "restricted gh shim" in probe(["--version"], True)
        broker.assert_not_called()
        shared = broker.return_value.getresponse.return_value.__enter__.return_value
        shared.status = 403
        probe(status)
        probe([*selected, "Octo"])
        https.assert_not_called()

        shared.status = 200
        shared.read.return_value = token.encode()
        api = https.return_value
        response = api.getresponse.return_value.__enter__.return_value
        response.status = 200
        response.read.return_value = b'{"login":"Octo","private":"github_pat_fixture"}'
        account = {
            "host": "github.com",
            "login": "Octo",
            "active": True,
            "state": "success",
        }
        assert json.loads(probe(status, True)) == {"hosts": {"github.com": [account]}}
        broker.return_value.request.assert_called_with("GET", "/readonly/token")
        https.assert_called_once_with("127.0.0.1", 8181, timeout=4)
        api.set_tunnel.assert_called_once_with("api.github.com", 443)
        assert api.request.call_args.args == ("GET", "/user")
        assert (
            api.request.call_args.kwargs["headers"]["Authorization"]
            == "Bearer " + token
        )
        assert probe([*selected, "octo"], True) == token + "\n"
        probe([*selected, "another"])

        # Revocation or replacement during /user must invalidate the lookup.
        shared.read.side_effect = [token.encode(), b"github_pat_changed"]
        probe(status)
        shared.read.side_effect = [token.encode(), OSError(token)]
        probe([*selected, "Octo"])
        shared.read.side_effect = None
        for code in (301, 401, 503):
            response.status = code
            probe(status)
        response.status = 200
        for payload in (
            b"invalid",
            b"[]",
            b'{"login":""}',
            b'{"login":"github_pat_fixture"}',
        ):
            response.read.return_value = payload
            probe(status)
        api.request.side_effect = TimeoutError(token)
        probe(status)


def test_shared_lookup(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    path = tmp_path / "broker"
    gh = tmp_path / "gh"
    gh.symlink_to(Path(github.__file__).parent / "image/gh-auth")
    policy = proxy.Policy({"api.github.com"})
    token = "github_pat_fixture"

    # Stand in for the pod's loopback-to-Unix relay.
    def connect(conn: http.client.HTTPConnection):
        conn.sock = socket.socket(socket.AF_UNIX)
        conn.sock.connect(str(path))

    def lookup(success: bool = False) -> str:
        with pytest.raises(SystemExit) as result:
            runpy.run_path(str(gh))
        out, err = capsys.readouterr()
        assert (result.value.code == 0) == success
        assert token not in err + str(result.value)
        assert out == (token + "\n" if success else "")
        return out

    with (
        grant_directory(tmp_path / "grants") as folder,
        github.GitHub(path, folder, policy) as server,
        serving(server),
        patch.object(github, "keyring", return_value=token) as store,
        patch("http.client.HTTPConnection.connect", connect),
        patch.object(sys, "argv", ["gh", "auth", "token", "--hostname", "github.com"]),
    ):
        github.grant(folder, ["edit", "readonly"])
        capsys.readouterr()
        store.side_effect = ValueError("Token sharing disabled")
        lookup()
        store.side_effect = None
        assert server.authorization(forge.Grant("readonly"), False) == "Bearer " + token
        cached = lookup(True)
        store.assert_called_with("get-shared", "readonly")
        with patch.object(sys, "argv", ["gh", "auth", "token", "--hostname", "other"]):
            lookup()
        with patch.object(sys, "argv", ["gh-auth", "edit", "gh", *sys.argv[1:]]):
            with pytest.raises(SystemExit) as result:
                runpy.run_path(str(gh.resolve()))
            assert result.value.code != 0
            assert not capsys.readouterr().out
        for target in ("edit/token", "readonly/token?profile=edit"):
            assert b"403" in request(path, target)
        assert b"403" in request(path, "readonly/token", "POST")
        policy.update("remove", ["api.github.com"])
        lookup()
        policy.update("reset", [])

        def block_api(*args: str):
            policy.update("remove", ["api.github.com"])
            return token

        store.side_effect = block_api
        lookup()
        policy.update("reset", [])
        store.side_effect = None
        lookup(True)
        grant = folder / "readonly.grant"
        grant.unlink()
        lookup()
        assert cached == token + "\n"  # Withdrawal cannot erase a caller's copy.
        grant.touch()

        def withdraw(*args: str):
            grant.unlink()
            return token

        store.side_effect = withdraw
        lookup()


def test_sharing_consent(capsys: pytest.CaptureFixture[str]):
    from t3_pod import _keyring

    token = "github_pat_fixture"
    digest = hashlib.sha256(token.encode()).hexdigest()
    secret = MagicMock()
    pat, consent = "local.gh-auth.Token", "local.t3-pod.ReadonlySharing"
    entries: dict[str, str] = {pat: token}

    def store(
        schema: str,
        attrs: dict[str, str],
        _: object,
        label: str,
        value: str,
        cancel: object,
    ):
        assert digest not in str(attrs) + label
        entries[schema] = value
        return True

    def schema_name(name: str, *_: object):
        return name

    def lookup(schema: str, *_: object):
        return entries.get(schema)

    def clear(schema: str, *_: object):
        return bool(entries.pop(schema, None))

    def search(schema: str, *_: object) -> list[str]:
        return [schema] if schema in entries else []

    secret.Schema.new.side_effect = schema_name
    secret.password_store_sync.side_effect = store
    secret.password_lookup_sync.side_effect = lookup
    secret.password_clear_sync.side_effect = clear
    secret.Service.get_sync.return_value.search_sync.side_effect = search

    def run(
        action: str, value: str = "", profile: str = "readonly", *, gitlab: str = ""
    ):
        with (
            patch.object(_keyring, "import_module", return_value=secret),
            patch.object(
                sys, "argv", ["bridge", action, profile, *([gitlab] if gitlab else [])]
            ),
            patch.object(sys, "stdin", io.StringIO(value)),
        ):
            _keyring.main()

    run("get")
    secret.Schema.new.assert_called_once()
    assert capsys.readouterr().out == token
    with pytest.raises(SystemExit, match="disabled"):
        run("get-shared")
    with pytest.raises(SystemExit, match="Only readonly"):
        run("get-shared", profile="edit")
    run("put-shared", token)
    assert entries == {pat: token, consent: digest}
    assert capsys.readouterr().out == ""
    run("get-shared")
    assert capsys.readouterr().out == token
    # Even an identical hostname and profile in the GitLab schema must
    # neither consume nor change the GitHub-only sharing consent.
    gl = "local.glab-auth.Token"
    for host in ("gitlab.com", "github.com"):
        run("put", "glpat-fixture", gitlab=host)
        assert entries == {pat: token, consent: digest, gl: "glpat-fixture"}
        for action in ("get-shared", "put-shared"):
            with pytest.raises(SystemExit, match="Only readonly"):
                run(action, "glpat-other", gitlab=host)
        assert entries == {pat: token, consent: digest, gl: "glpat-fixture"}
        run("delete", gitlab=host)
        assert entries == {pat: token, consent: digest}
    assert capsys.readouterr().out == ""
    entries[pat] = "ghp_external"
    with pytest.raises(SystemExit, match="disabled"):
        run("get-shared")
    run("put-shared", token)
    run("put", token)
    assert entries == {pat: token}
    run("put-shared", token)
    run("delete")
    assert not entries
    run("put", token)
    with pytest.raises(SystemExit, match="disabled"):
        run("get-shared")
    run("put-shared", token)
    with patch.object(secret, "password_clear_sync", return_value=False):
        with pytest.raises(SystemExit, match="clear previous"):
            run("put", "ghp_replacement")
        assert entries[pat] == token
    with patch.object(secret, "password_store_sync", return_value=False):
        with pytest.raises(SystemExit, match="save GitHub"):
            run("put-shared", "ghp_replacement")
        assert entries == {pat: token}
    with patch.object(secret, "password_store_sync", side_effect=[True, False]):
        with pytest.raises(SystemExit, match="enable sharing"):
            run("put-shared", token)
        with pytest.raises(SystemExit, match="disabled"):
            run("get-shared")
    assert capsys.readouterr() == ("", "")
