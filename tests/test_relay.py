import socket
import subprocess
import tempfile
from contextlib import ExitStack, contextmanager
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import pytest

from t3_pod import cli, relay
from t3_pod.runtime import serving


@pytest.mark.parametrize(
    "target",
    [
        "localhost:80",
        "127.1:80",
        "127.0.0.1:80",
        "169.254.1.2:80",
        "0.0.0.0:80",
        "224.0.0.1:80",
        "255.255.255.255:80",
        "::1:80",
        "10.0.0.1",
        "10.0.0.1:*",
        "10.0.0.1:0",
        "10.0.0.1:65536",
        "10.0.0.1:080",
        "10.0.0.1:80\n",
        "10.0.0.1:80/../proxy",
    ],
)
def test_invalid_endpoint(target: str):
    with pytest.raises(ValueError):
        relay.endpoint(target)


@contextmanager
def session():
    with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
        folder = Path(tmp) / ("a" * 64)
        bridge = Path(tmp) / "egress"
        folder.mkdir()
        bridge.mkdir()
        with relay.control(folder, bridge) as control, serving(control):
            yield folder, bridge


def test_grants(capsys: pytest.CaptureFixture[str]):
    target = "192.0.2.1:5000"
    assert relay.endpoint(target) == ("192.0.2.1", 5000)
    with (
        socket.create_server(("127.0.0.1", 0)) as fixture,
        patch.object(relay, "Endpoint") as identity,
        patch.object(relay, "endpoint", return_value=fixture.getsockname()),
        patch.object(cli, "podman", return_value="true"),
        patch.object(cli, "Workspace") as workspace,
        socket.socket(socket.AF_UNIX) as client,
    ):
        fixture.settimeout(3)
        client.settimeout(3)
        identity.return_value.changed.return_value = False
        with session() as (folder, bridge), session() as (other, isolated):
            workspace.return_value.state = folder.parent
            workspace.return_value.current.return_value = folder.name
            assert cli.main(["tcp"]) == 0
            assert "TCP grants: none" in capsys.readouterr().out
            assert not list(bridge.iterdir())
            assert cli.main(["tcp", "--grant", target]) == 0
            assert target in capsys.readouterr().out
            assert relay.request(other, "list") == "TCP grants: none"
            for path in (
                isolated / "tcp-192.0.2.1-5000",
                bridge / "tcp-192.0.2.2-5000",
                bridge / "tcp-192.0.2.1-5001",
                bridge / "control",
            ):
                with pytest.raises(FileNotFoundError):
                    client.connect(str(path))
            path = str(bridge / "tcp-192.0.2.1-5000")
            client.connect(path)
            with fixture.accept()[0] as peer:
                peer.settimeout(3)
                client.sendall(b"grant 192.0.2.2:5001\n")
                assert peer.recv(128) == b"grant 192.0.2.2:5001\n"
                assert relay.request(folder, "list") == "TCP grants: " + target
                peer.sendall(b"ok")
                assert client.recv(2) == b"ok"
                assert cli.main(["tcp", "--revoke", target]) == 0
                assert peer.recv(1) == client.recv(1) == b""
            assert not list(bridge.iterdir())
            relay.request(folder, "grant " + target)
            identity.return_value.changed.return_value = True
            with socket.socket(socket.AF_UNIX) as denied:
                denied.settimeout(3)
                denied.connect(path)
                assert denied.recv(1) == b""
            with pytest.raises(ValueError, match="lifetime"):
                relay.request(folder, "list")
            assert not list(bridge.iterdir())
        identity.return_value.changed.return_value = False
        with session() as (fresh, bridge):
            assert relay.request(fresh, "list") == "TCP grants: none"
            assert not list(bridge.iterdir())


def test_invalid_grant_state():
    with patch.object(relay, "Endpoint") as identity, session() as (folder, bridge):
        identity.return_value.changed.return_value = False
        target = "192.0.2.1:5000"
        with pytest.raises(ValueError, match="grant state"):
            relay.request(folder, "revoke " + target)
        assert not list(bridge.iterdir())
        expected = relay.request(folder, "grant " + target)
        for bad in (
            "grant " + target,
            "clear " + target,
            "grant 127.0.0.1:80",
            "revoke 192.0.2.1:5001",
            "grant " + target + " ",
        ):
            with pytest.raises(ValueError):
                relay.request(folder, bad)
            assert relay.request(folder, "list") == expected
        assert relay.request(folder, "revoke " + target) == "TCP grants: none"


@pytest.mark.parametrize(
    "args",
    [
        ["--project", "/fixture", "tcp"],
        ["tcp", "--grant", "192.0.2.1:5000", "--revoke", "192.0.2.1:5000"],
        ["tcp", "--gr", "192.0.2.1:5000"],
        ["tcp", "--allow", "example.org"],
        ["https", "--grant", "192.0.2.1:5000"],
    ],
)
def test_tcp_option_order(args: list[str]):
    with patch.object(cli, "podman") as podman, pytest.raises(SystemExit) as exc:
        cli.main(args)
    assert exc.value.code == 2
    podman.assert_not_called()


def test_revoke_after_refused_connection():
    with (
        socket.socket() as refused,
        patch.object(relay, "Endpoint") as identity,
        session() as (folder, bridge),
    ):
        identity.return_value.changed.return_value = False
        refused.bind(("127.0.0.1", 0))
        with patch.object(relay, "endpoint", return_value=refused.getsockname()):
            relay.request(folder, "grant 192.0.2.1:5000")
            path = str(bridge / "tcp-192.0.2.1-5000")
            with socket.socket(socket.AF_UNIX) as client:
                client.settimeout(3)
                client.connect(path)
                assert client.recv(1) == b""
            assert relay.request(folder, "revoke 192.0.2.1:5000") == "TCP grants: none"
            with (
                socket.socket(socket.AF_UNIX) as denied,
                pytest.raises(FileNotFoundError),
            ):
                denied.connect(path)


def test_connection_limit():
    with (
        socket.create_server(("127.0.0.1", 0)) as fixture,
        patch.object(relay, "Endpoint") as identity,
        patch.object(relay, "endpoint", return_value=fixture.getsockname()),
        session() as (folder, bridge),
        ExitStack() as stack,
    ):
        fixture.settimeout(3)
        identity.return_value.changed.return_value = False
        relay.request(folder, "grant 192.0.2.1:5000")
        path = str(bridge / "tcp-192.0.2.1-5000")
        peers: list[socket.socket] = []
        for _ in range(32):
            client = stack.enter_context(socket.socket(socket.AF_UNIX))
            client.settimeout(3)
            client.connect(path)
            peer = stack.enter_context(fixture.accept()[0])
            peer.settimeout(3)
            peers.append(peer)
        with socket.socket(socket.AF_UNIX) as overflow:
            overflow.settimeout(3)
            overflow.connect(path)
            assert overflow.recv(1) == b""
        relay.request(folder, "revoke 192.0.2.1:5000")
        assert all(peer.recv(1) == b"" for peer in peers)


@pytest.mark.parametrize(
    "reply",
    [b"", b"TCP grants: none", b"TCP grants: *\n", b"TCP grants: 127.0.0.1:80\n"],
)
def test_invalid_grant_reply_stops_verify(tmp_path: Path, reply: bytes):
    with (
        patch.object(cli, "podman", return_value="true"),
        patch.object(cli, "Workspace") as workspace,
        patch.object(cli.subprocess, "call") as execute,
        patch.object(relay.socket, "socket") as client,
    ):
        workspace.return_value.state = tmp_path
        workspace.return_value.current.return_value = "session"
        (tmp_path / "session").mkdir()
        stream = client.return_value.__enter__.return_value.makefile.return_value
        stream.__enter__.return_value = BytesIO(reply)
        assert cli.main(["verify"]) == 1
        execute.assert_not_called()


def test_window_outlasts_a_podman_hiccup():
    from t3_pod.endpoint import Endpoint

    answers = [b"t0", None, None, b"t0", *[None] * 4]
    with patch.object(Endpoint, "state", side_effect=[b"t0", *answers, None]):
        endpoint = Endpoint("c" * 64)
        assert [endpoint.ended() for _ in answers] == [None] * len(answers)
        assert endpoint.ended() == "podman stopped answering about the T3 container"
    with patch.object(Endpoint, "state", side_effect=[b"t0", b""]):
        assert Endpoint("c" * 64).ended() == "the T3 container stopped or restarted"


def test_removed_container_ends_the_window_at_once():
    from t3_pod.endpoint import Endpoint

    ran = [
        subprocess.CompletedProcess([], 0, b"t0\n", b""),
        subprocess.CompletedProcess([], 125, b"", b"Error: no such container c\n"),
    ]
    with patch.object(subprocess, "run", side_effect=ran):
        endpoint = Endpoint("c" * 64)
        assert endpoint.ended() == "the T3 container stopped or restarted"
    assert endpoint.gone


@pytest.mark.parametrize(
    "display, port",
    [
        ("localhost:10.0", 6010),
        ("localhost:10", 6010),
        ("127.0.0.1:21", 6021),
        (":0", None),
        ("unix:0", None),
        (":1.0", None),
        ("otherhost:10.0", None),
        ("", None),
    ],
)
def test_tcp_display_gets_a_relay(display: str, port: int | None):
    from t3_pod import window

    assert list(window.x_display({"DISPLAY": display})) == ([port] if port else [])


def test_confined_relays_each_port():
    from t3_pod import window

    with (
        socket.create_server(("127.0.0.1", 0)) as main,
        socket.create_server(("127.0.0.1", 0)) as display,
    ):
        port, other = main.getsockname()[1], display.getsockname()[1]
        with window.Confined(port, more={6010: window.to_port(other)}) as confined:
            for n, server in ((port, main), (6010, display)):
                with socket.socket(socket.AF_UNIX) as client:
                    client.connect(f"{confined.folder}/{n}")
                    conn, _ = server.accept()
                    with conn:
                        conn.sendall(b"hi")
                        assert client.recv(2) == b"hi"
