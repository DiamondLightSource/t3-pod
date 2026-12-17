"""Live policy tests with real Unix sockets and a loopback-only upstream."""

import socket
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path
from threading import Event
from unittest.mock import patch

import pytest

from t3_pod import cli, control, engine, proxy, relay, runtime
from t3_pod.control import command
from t3_pod.runtime import grant_directory, serving

from .test_relay import namespace


def connect(path: Path, host: str, status: int, port: int = 443):
    client = socket.socket(socket.AF_UNIX)
    client.settimeout(3)
    client.connect(str(path))
    client.sendall(f"CONNECT {host}:{port} HTTP/1.1\r\n\r\n".encode())
    assert client.recv(512).split()[1] == str(status).encode()
    return client


def test_live(tmp_path: Path):
    policy = proxy.Policy(None)
    folder = tmp_path / ("a" * 64)
    path = tmp_path / "proxy"
    with (
        grant_directory(folder),
        control.address(folder) as address,
        control.Control(address, policy) as server,
        serving(server),
        proxy.Broker(path, policy) as broker,
        serving(broker),
        socket.create_server(("127.0.0.1", 0)) as listener,
        patch.object(proxy, "resolve", return_value=listener.getsockname()) as dns,
    ):
        listener.settimeout(3)
        assert command(folder, "list", []) is None
        with socket.socket(socket.AF_UNIX) as malformed:
            malformed.settimeout(3)
            malformed.connect(address)
            malformed.sendall(b'["set",null]')
            malformed.shutdown(socket.SHUT_WR)
            assert b"Invalid command" in malformed.recv(512)
        assert command(folder, "list", []) is None
        with pytest.raises(ValueError):
            command(folder, "remove", ["example.org"])
        rules = {"*.example.org", "other.org"}
        assert command(folder, "set", ["*.EXAMPLE.ORG", "other.org"]) == rules
        for bad in ("*", "*.local", "123.1.1.1", "ab*.org", "K.org", "a.org\n"):
            with pytest.raises(ValueError):
                command(folder, "set", ["new.org", bad])
        assert command(folder, "list", []) == rules
        connect(path, "example.org", 403).close()
        dns.assert_not_called()
        with (
            connect(path, "a.b.example.org", 200) as first,
            listener.accept()[0] as upstream,
            connect(path, "other.org", 200) as second,
            listener.accept()[0] as retained,
        ):
            upstream.settimeout(3)
            retained.settimeout(3)
            assert command(folder, "remove", ["*.example.org"]) == {"other.org"}
            assert upstream.recv(1) == first.recv(1) == b""
            second.sendall(b"x")
            assert retained.recv(1) == b"x"
            assert command(folder, "remove", ["other.org"]) == set()
            assert second.recv(1) == b""
        connect(path, "other.org", 403).close()
        assert command(folder, "reset", []) is None
        assert command(folder, "set", []) == set()
        (folder / "https").unlink()
        with pytest.raises(OSError):
            command(folder, "reset", [])
        connect(path, "other.org", 403).close()


@contextmanager
def live_policy(folder: Path, policy: proxy.Policy):
    with (
        grant_directory(folder),
        control.address(folder) as address,
        control.Control(address, policy) as server,
        serving(server),
    ):
        yield


def test_agents_only(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    folder = tmp_path / "session"
    other = tmp_path / "other"
    path = tmp_path / "proxy"
    policy = proxy.Policy({"pypi.org", "chatgpt.com"})
    hosts = [
        "api.anthropic.com",
        "auth.openai.com",
        "chatgpt.com",
        "platform.claude.com",
    ]
    with (
        patch.object(cli, "Workspace") as workspace,
        patch.object(cli, "podman", return_value="true"),
        live_policy(folder, policy),
        live_policy(other, proxy.Policy(None)),
        proxy.Broker(path, policy) as broker,
        serving(broker),
        socket.create_server(("127.0.0.1", 0)) as listener,
        patch.object(proxy, "resolve", return_value=listener.getsockname()),
    ):
        workspace.return_value.state = tmp_path
        workspace.return_value.current.return_value = folder.name
        listener.settimeout(3)
        with (
            connect(path, "pypi.org", 200) as package,
            listener.accept()[0] as upstream,
            connect(path, "chatgpt.com", 200) as agent,
            listener.accept()[0] as retained,
        ):
            upstream.settimeout(3)
            retained.settimeout(3)
            for action in ("--agents-only", "--list"):
                assert cli.main(["https", action]) == 0
                assert capsys.readouterr().out.splitlines() == hosts
            assert command(other, "list", []) is None
            assert package.recv(1) == upstream.recv(1) == b""
            agent.sendall(b"x")
            assert retained.recv(1) == b"x"
            for host in ("pypi.org", "github.com", "api.github.com", "sub.chatgpt.com"):
                connect(path, host, 403).close()
            for host in hosts:
                with connect(path, host, 200), listener.accept()[0]:
                    pass
            assert cli.main(["https", "--deny-all"]) == 0
            assert agent.recv(1) == b""
            for host in hosts:
                connect(path, host, 403).close()
            assert cli.main(["https", "--reset"]) == 0
            assert command(folder, "list", []) == {"pypi.org", "chatgpt.com"}


def test_concurrent_withdrawal(tmp_path: Path):
    path = tmp_path / "proxy"
    policy = proxy.Policy({"example.org"})
    started, resume = Event(), Event()

    def resolve(host: str, port: int):
        started.set()
        assert resume.wait(3)
        return "127.0.0.1", 1

    with (
        proxy.Broker(path, policy) as broker,
        serving(broker),
        patch.object(proxy, "resolve", side_effect=resolve),
        ThreadPoolExecutor() as pool,
    ):
        pending = pool.submit(connect, path, "example.org", 403)
        assert started.wait(3)
        policy.update("set", [])
        resume.set()
        pending.result().close()


def test_session_scope(tmp_path: Path):
    a, b = tmp_path / "a", tmp_path / "b"
    with (
        live_policy(a, proxy.Policy({"example.org"})),
        live_policy(b, proxy.Policy(None)),
    ):
        assert command(a, "set", []) == set()
        assert command(b, "list", []) is None
        assert command(a, "reset", []) == {"example.org"}
        command(a, "set", [])
    with (
        grant_directory(a),
        control.address(a) as fresh,
        control.Control(fresh, proxy.Policy(None)) as restarted,
        serving(restarted),
    ):
        assert command(a, "list", []) is None


def test_allowlist_cannot_override_routes(tmp_path: Path):
    path = tmp_path / "proxy"
    policy = proxy.Policy(None)
    original = socket.socket.connect

    def unix_only(sock: socket.socket, address: str):
        assert sock.family == socket.AF_UNIX
        original(sock, address)

    with (
        proxy.Broker(path, policy) as broker,
        serving(broker),
        patch.object(socket.socket, "connect", unix_only),
        patch("socket.getaddrinfo") as lookup,
        patch("subprocess.check_output", return_value=b'[{"dst":"9.9.9.0/24"}]'),
    ):
        policy.update("set", ["example.org", "example.org:8443"])
        for ip in ("10.0.0.1", "192.168.1.1", "9.9.9.9"):
            lookup.return_value = [
                (socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 443))
            ]
            connect(path, "example.org", 403).close()
            connect(path, "example.org", 403, 8443).close()


def test_withdraw_before_registration():
    policy = proxy.Policy(None)
    upstream, peer = socket.socketpair()
    with upstream, peer:
        policy.update("set", [])
        with (
            pytest.raises(ValueError, match="withdrawn"),
            policy.track("example.org", upstream),
        ):
            pytest.fail("withdrawn upstream admitted")


@pytest.mark.parametrize("devcontainer", [False, True])
def test_https_cli_and_verify(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], devcontainer: bool
):
    cid = "a" * 64
    project = tmp_path / "project"
    project.mkdir()
    args = ["--project", str(project)]
    policy = proxy.Policy({"launch.example"})
    with (
        patch.object(runtime, "STATE", tmp_path / "state"),
        patch.object(runtime, "podman", return_value=cid),
        patch.object(cli, "podman", return_value="true"),
        patch.object(cli.subprocess, "call", return_value=0) as execute,
    ):
        workspace = runtime.Workspace(project)
        workspace.record.write_text(cid)
        with (
            grant_directory(workspace.state / cid) as folder,
            namespace(),
            relay.control(folder) as tcp,
            serving(tcp),
            control.address(folder) as address,
            control.Control(address, policy) as server,
            serving(server),
        ):
            if devcontainer:
                (folder / "devcontainer").touch()

            def https(*options: str):
                assert cli.main(["https", *args, *options]) == 0
                return capsys.readouterr().out.strip()

            def verify(expected: str):
                assert cli.main(["verify", *args]) == 0
                assert "TCP grants: 192.0.2.1:5000\n" in capsys.readouterr().out
                execute.assert_called_once_with(
                    [
                        "podman",
                        "exec",
                        "--env",
                        f"T3_POD_PYPI={expected}",
                        cid,
                        *engine.VERIFY,
                    ]
                )
                execute.reset_mock()

            assert https("--list") == "launch.example"
            assert (
                https("--set", "PyPI.org", "*.example.org") == "*.example.org\npypi.org"
            )
            target = "192.0.2.1:5000"
            assert cli.main(["tcp", *args, "--grant", target]) == 0
            assert capsys.readouterr().out.strip() == "TCP grants: " + target
            verify("allow")
            assert https("--remove", "*.example.org") == "pypi.org"
            https("--agents-only")
            verify("deny")
            assert https("--deny-all") == "All destinations denied"
            verify("deny")
            assert cli.main(["tcp", "--revoke", target, *args]) == 0
            assert capsys.readouterr().out.strip() == "TCP grants: none"
            assert cli.main(["https", *args, "--set", "pypi.org", "bad.local"]) == 1
            assert https() == "All destinations denied"
            assert https("--reset") == "launch.example"
            assert https("--list") == "launch.example"
        assert cli.main(["verify", *args]) == 1
        execute.assert_not_called()


def test_invalid_commands_preserve_denial(tmp_path: Path):
    policy = proxy.Policy(None)
    with (
        control.address(tmp_path) as address,
        control.Control(address, policy) as server,
        serving(server),
    ):
        command(tmp_path, "set", [])
        for action, values in [
            ("unknown", []),
            ("reset", ["example.org"]),
            ("remove", []),
            ("list", ["example.org"]),
            ("set", ["example.org", "127.0.0.1"]),
        ]:
            with pytest.raises(ValueError):
                command(tmp_path, action, values)
            assert command(tmp_path, "list", []) == set()


@pytest.mark.parametrize("reply", [b"", b"{}", b"[null]", b'["bad.local"]', b'["*"]'])
def test_invalid_verify_response(tmp_path: Path, reply: bytes):
    with (
        patch.object(cli, "podman", return_value="true"),
        patch.object(cli, "Workspace") as workspace,
        patch.object(cli.subprocess, "call") as execute,
        patch.object(relay, "request", return_value="TCP grants: none"),
        patch.object(control.socket, "socket") as client,
    ):
        workspace.return_value.state = tmp_path
        workspace.return_value.current.return_value = "session"
        (tmp_path / "session").mkdir()
        stream = client.return_value.__enter__.return_value.makefile.return_value
        stream.__enter__.return_value = BytesIO(reply)
        assert cli.main(["verify"]) == 1
        execute.assert_not_called()


@pytest.mark.parametrize("reply", [b"null", b'["pypi.org"]'])
def test_deny_all_requires_empty_confirmation(tmp_path: Path, reply: bytes):
    with patch.object(control.socket, "socket") as client:
        stream = client.return_value.__enter__.return_value.makefile.return_value
        stream.__enter__.return_value = BytesIO(reply)
        with pytest.raises(ValueError):
            command(tmp_path, "set", [])


def test_exact_port_policy(tmp_path: Path):
    policy = proxy.Policy(None)
    path = tmp_path / "proxy"
    with (
        proxy.Broker(path, policy) as broker,
        serving(broker),
        socket.create_server(("127.0.0.1", 0)) as fixture,
        patch.object(proxy, "resolve", return_value=fixture.getsockname()) as dns,
    ):
        fixture.settimeout(3)
        connect(path, "dev.example.org", 403, 8443).close()
        policy.update("set", ["*.example.org", "dev.example.org"])
        connect(path, "dev.example.org", 403, 8443).close()
        rule = "dev.example.org:8443"
        policy.update("set", [rule])
        for bad in (
            "*.example.org:8443",
            "a.org:0",
            "a.org:65536",
            "a.org:0443",
            "a.org:22",
            "a.org:23",
            "a.org:443:80",
            "127.0.0.1:8443",
        ):
            with pytest.raises(ValueError):
                policy.update("set", [bad])
        connect(path, "dev.example.org", 403).close()
        connect(path, "other.example.org", 403, 8443).close()
        dns.assert_not_called()
        with (
            connect(path, "dev.example.org", 200, 8443) as client,
            fixture.accept()[0] as peer,
        ):
            dns.assert_called_once_with("dev.example.org", 8443)
            peer.settimeout(3)
            policy.update("reset", [])
            assert client.recv(1) == peer.recv(1) == b""
