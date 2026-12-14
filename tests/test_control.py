"""Live policy tests with real Unix sockets and a loopback-only upstream."""

import socket
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from unittest.mock import patch

import pytest

from t3_pod import control, proxy
from t3_pod.control import command
from t3_pod.runtime import grant_directory, serving


def connect(path: Path, host: str, status: int):
    client = socket.socket(socket.AF_UNIX)
    client.settimeout(3)
    client.connect(str(path))
    client.sendall(f"CONNECT {host}:443 HTTP/1.1\r\n\r\n".encode())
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


def test_concurrent_withdrawal(tmp_path: Path):
    path = tmp_path / "proxy"
    policy = proxy.Policy({"example.org"})
    started, resume = Event(), Event()

    def resolve(host: str):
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
        grant_directory(a),
        grant_directory(b),
        control.address(a) as left,
        control.address(b) as right,
        control.Control(left, proxy.Policy({"example.org"})) as first,
        control.Control(right, proxy.Policy(None)) as second,
        serving(first),
        serving(second),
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
        policy.update("set", ["example.org"])
        for ip in ("10.0.0.1", "192.168.1.1", "9.9.9.9"):
            lookup.return_value = [
                (socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 443))
            ]
            connect(path, "example.org", 403).close()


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
