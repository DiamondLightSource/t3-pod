"""GitLab requests over real session sockets with fixture DNS, TLS and keyring."""

import base64
import io
import ipaddress
import runpy
import socket
import sys
from pathlib import Path
from unittest.mock import call, patch

import pytest

from t3_pod import cli, control, forge, gitlab, proxy
from t3_pod.runtime import serving

from .test_github import request

HOST = "git.example.org"
PIN = "10.20.30.40"
TOKEN = "glpat-" + "fixture"


def test_host_commands(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    policy = proxy.Policy(None)
    path = tmp_path / "gitlab"
    folder = tmp_path / "session"
    folder.mkdir()
    cmd = ["glab-auth", "--host", HOST]
    with (
        gitlab.GitLab(path, folder, policy) as server,
        serving(server),
        control.address(folder) as addr,
        control.Control(addr, policy, server.update) as host,
        serving(host),
        patch.object(cli, "Workspace") as space,
        patch.object(cli, "podman", return_value="true"),
        patch.object(sys.stdin, "isatty", return_value=True),
        patch("getpass.getpass", return_value=TOKEN) as secret,
        patch("builtins.input", side_effect=["", "y"]) as answer,
        patch.object(gitlab, "keyring", return_value="edit\n") as ring,
    ):
        space.return_value.state = tmp_path
        space.return_value.current.return_value = "session"
        assert cli.main([*cmd, "--add", "readonly"]) == 0
        assert ring.call_args_list == [
            call("status", gitlab=HOST),
            call("put", "readonly", TOKEN, gitlab=HOST),
        ]
        answer.assert_not_called()
        secret.reset_mock()
        ring.side_effect = ValueError("Keyring unavailable")
        assert cli.main([*cmd, "--add", "edit"]) == 1
        ring.side_effect = None
        ring.reset_mock()
        assert cli.main([*cmd, "--add", "edit"]) == 1
        ring.assert_called_once_with("status", gitlab=HOST)
        secret.assert_not_called()
        out, err = capsys.readouterr()
        assert f"edit is already saved for {HOST}. Replace its token?" in out
        assert "edit not replaced. Nothing changed." in err
        assert cli.main([*cmd, "--add", "edit"]) == 0
        ring.assert_called_with("put", "edit", TOKEN, gitlab=HOST)
        ring.return_value = TOKEN
        assert server.profiles() == []
        assert cli.main([*cmd, "--grant", "readonly", "--internal-ip", PIN]) == 0
        ring.assert_called_with("get", "readonly", gitlab=HOST)
        assert cli.main(["glab-auth", "--list"]) == 0
        assert f"{HOST} readonly {PIN}" in capsys.readouterr().out
        assert f"{HOST} readonly".encode() in request(path, "profiles")
        assert PIN.encode() not in request(path, "profiles")
        assert not forge.active_profiles(folder)
        assert policy.rules is None
        grant = server.grant("readonly", HOST)
        left, right = socket.socketpair()
        with left, right, server.track(grant, left):
            right.settimeout(2)
            assert cli.main([*cmd, "--remove", "readonly"]) == 0
            assert right.recv(1) == b""
        assert server.profiles() == []
        server.update(["grant", HOST, "readonly", PIN])
        with (
            socket.socket() as raw,
            pytest.raises(ValueError),
            server.track(grant, raw),
        ):
            pytest.fail("stale request accepted")
        assert cli.main([*cmd, "--delete", "readonly"]) == 0
        ring.assert_called_with("delete", "readonly", gitlab=HOST)
        assert TOKEN not in str(capsys.readouterr())
    assert server.profiles() == []


def glab_grant(*args: str) -> int:
    return cli.main(["glab-auth", "--host", HOST, "--grant", "readonly", *args])


def dns_answers(*ips: str):
    return [(0, 0, 0, "", (ip, 443)) for ip in ips]


def test_internal_grant(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    with (
        patch.object(cli, "Workspace") as space,
        patch.object(cli, "podman", return_value="true"),
        patch.object(gitlab, "keyring", return_value=TOKEN),
        patch.object(
            control, "command", return_value={f"{HOST} readonly {PIN}"}
        ) as command,
        # Repeated answers for one address are still a single address.
        patch("socket.getaddrinfo", return_value=dns_answers(PIN, PIN)) as dns,
    ):
        space.return_value.state = tmp_path
        space.return_value.current.return_value = "session"
        assert glab_grant("--internal") == 0
        dns.assert_called_once_with(HOST + ".", 443, socket.AF_INET, socket.SOCK_STREAM)
        pinned = call(tmp_path / "session", "gitlab", ["grant", HOST, "readonly", PIN])
        assert command.call_args_list == [pinned]
        assert f"Pinned {HOST} to {PIN}." in capsys.readouterr().out
        # An explicit pin sends the same grant without a lookup.
        assert glab_grant("--internal-ip", PIN) == 0
        assert command.call_args_list == [pinned, pinned]
        dns.assert_called_once()


@pytest.mark.parametrize(
    ("answers", "message"),
    [
        (socket.gaierror(), f"Cannot resolve {HOST}"),
        ([PIN, "10.20.30.41"], f"more than one IPv4 address ({PIN}, 10.20.30.41)"),
        ([PIN, "1.1.1.1"], f"more than one IPv4 address (1.1.1.1, {PIN})"),
        (["1.1.1.1"], "public address (1.1.1.1). Grant without --internal."),
        (["1.0.0.1", "1.1.1.1"], "Grant without --internal."),
        (["127.0.0.1"], "resolves to 127.0.0.1. Expected an RFC 1918 address"),
        (["100.64.0.1"], "resolves to 100.64.0.1. Expected an RFC 1918 address"),
    ],
)
def test_internal_refused(
    answers: list[str] | OSError, message: str, capsys: pytest.CaptureFixture[str]
):
    dns = [answers] if isinstance(answers, OSError) else [dns_answers(*answers)]
    with (
        patch.object(cli, "Workspace"),
        patch.object(cli, "podman", return_value="true"),
        patch.object(gitlab, "keyring", return_value=TOKEN),
        patch.object(control, "command") as command,
        patch("socket.getaddrinfo", side_effect=dns),
    ):
        assert glab_grant("--internal") == 1
        command.assert_not_called()
    assert message in capsys.readouterr().err


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--grant", "edit", "--internal", "--internal-ip", PIN], "not allowed with"),
        (["--remove", "edit", "--internal"], "--internal requires --grant"),
    ],
)
def test_internal_usage(
    args: list[str], message: str, capsys: pytest.CaptureFixture[str]
):
    with pytest.raises(SystemExit):
        cli.main(["glab-auth", "--host", HOST, *args])
    assert message in capsys.readouterr().err


def test_reject_invalid_grant():
    for host in ("10.1.2.3", "a.local", "*.example.org", HOST + ":443", "x/y"):
        with pytest.raises(ValueError):
            gitlab.validate(host, "readonly")
    for ip in ("127.0.0.1", "169.254.169.254", "::1", "1.1.1.1", PIN + "/24"):
        with pytest.raises(ValueError):
            gitlab.validate(HOST, "edit", ip)
    with pytest.raises(ValueError):
        gitlab.pat("github_pat_fixture")


def test_broker(tmp_path: Path):
    path = tmp_path / "gitlab"
    policy = proxy.Policy(None)
    target = f"readonly/{HOST}/api/projects/group%2Fsub%2Frepo/issues/42"
    git = f"edit/{HOST}/git/group/sub/repo.git/git-receive-pack"
    with (
        gitlab.GitLab(path, tmp_path, policy) as server,
        serving(server),
        patch.object(gitlab, "keyring", return_value=TOKEN) as ring,
        patch("socket.getaddrinfo") as dns,
        patch.object(proxy, "routes", return_value=[]) as routes,
        patch("socket.create_connection") as dial,
        patch.object(forge, "tls_context") as tls,
        patch("http.client.HTTPSConnection") as conn,
    ):
        server.update(["grant", HOST, "readonly", ""])
        (tmp_path / "edit.grant").touch()
        (tmp_path / "readonly.grant").touch()
        for endpoint in (
            "readonly/token",
            f"readonly/{HOST}/token",
            f"readonly/{HOST}/api/token",
        ):
            assert b"403" in request(path, endpoint)
        for bad in (
            f"readonly/{HOST}/api/projects/123",
            target.removesuffix("/issues/42"),
            target.replace(HOST, "gitlab.com"),
            target.replace("issues/42", "issues/42?x=1"),
            target.replace("group", ".."),
            target.replace("issues/42", "variables"),
            git.replace("edit", "readonly"),
            git,
        ):
            assert b"403" in request(path, bad, "POST" if "pack" in bad else "GET")
        dns.assert_not_called()
        answer = (0, 0, 0, "", (PIN, 443))
        dns.return_value = [answer]
        assert b"403" in request(path, target)
        server.update(["grant", HOST, "readonly", PIN])
        policy.update("set", [HOST + ":8443"])
        dns.reset_mock()
        assert b"403" in request(path, target)
        dns.assert_not_called()
        policy.update("set", [HOST + ":443", HOST + ":8443"])
        # The CONNECT resolver stays public-only even with a live GitLab pin.
        for port in (443, 8443):
            assert proxy.resolve(HOST, port) is None
        routes.return_value = [ipaddress.IPv4Network(PIN)]
        assert b"403" in request(path, target)
        routes.return_value = [ipaddress.IPv4Network("10.0.0.0/8")]
        dns.return_value = [answer, (0, 0, 0, "", ("1.1.1.1", 443))]
        assert b"403" in request(path, target)
        # A moved server is refused with advice, without naming either address.
        dns.return_value = dns_answers("10.20.30.41")
        reply = request(path, target)
        assert b"403 GitLab address does not match the grant." in reply
        assert b"Grant again on the host." in reply
        assert b"10.20.30" not in reply
        ring.assert_not_called()
        dial.assert_not_called()
        dns.return_value = [answer]
        response = conn.return_value.getresponse.return_value.__enter__.return_value
        response.status = 200
        response.getheader.return_value = "application/json"
        response.read.side_effect = [b"{}", b""]
        reply = request(path, target)
        assert b"200 OK" in reply and TOKEN.encode() not in reply
        ring.assert_called_once_with("get", "readonly", gitlab=HOST)
        dns.assert_called_with(HOST + ".", 443, socket.AF_INET, socket.SOCK_STREAM)
        dial.assert_called_once_with((PIN, 443), timeout=30)
        assert tls.return_value.wrap_socket.call_args.kwargs["server_hostname"] == HOST
        method, endpoint, body, headers = conn.return_value.request.call_args.args
        assert (method, endpoint, body) == (
            "GET",
            "/api/v4/projects/group%2Fsub%2Frepo/issues/42",
            None,
        )
        assert headers["Authorization"] == "Bearer " + TOKEN
        server.update(["grant", HOST, "edit", ""])
        dns.return_value = [(0, 0, 0, "", ("1.1.1.1", 443))]
        response.status = 302
        assert b"502" in request(path, git, "POST", body=b"pack")
        assert conn.return_value.request.call_count == 2
        ring.assert_called_with("get", "edit", gitlab=HOST)
        method, endpoint, body, headers = conn.return_value.request.call_args.args
        assert (method, endpoint, body) == (
            "POST",
            "/group/sub/repo.git/git-receive-pack",
            b"pack",
        )
        assert (
            base64.b64decode(headers["Authorization"][6:])
            == ("oauth2:" + TOKEN).encode()
        )
        policy.update("set", [])
        assert b"403" in request(path, target)
        assert dial.call_count == 2


def test_glab_client():
    args = ["-C", "sub", "fetch", "origin"]
    client = Path(gitlab.__file__).parent / "image/glab"
    with (
        patch.object(sys, "argv", ["glab", "api", "projects/42/issues"]),
        patch("http.client.HTTPConnection") as conn,
    ):
        response = conn.return_value.getresponse.return_value
        response.status = 200
        response.read = io.BytesIO(b"{}").read
        runpy.run_path(str(client))
        conn.return_value.request.assert_called_once_with(
            "GET", "/readonly/gitlab.com/api/projects/42/issues"
        )
    with (
        patch.object(
            sys,
            "argv",
            ["glab", "--hostname", HOST, "--profile", "edit", "git", *args],
        ),
        patch("os.execvp", side_effect=SystemExit) as execute,
        pytest.raises(SystemExit),
    ):
        runpy.run_path(str(client))
    assert (
        f"url.http://127.0.0.1:8183/edit/{HOST}/git/.insteadOf=https://{HOST}/"
        in execute.call_args.args[1]
    )
    assert execute.call_args.args[1][-len(args) :] == args
