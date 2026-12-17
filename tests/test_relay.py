import contextlib
import ipaddress
import json
import socket
import subprocess
import tempfile
import time
from collections.abc import Generator
from contextlib import ExitStack, contextmanager
from io import BytesIO
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from t3_pod import cli, relay
from t3_pod.runtime import serving


@pytest.mark.parametrize(
    "value, text, ports",
    [
        ("192.0.2.1", "192.0.2.1", ()),
        ("192.0.2.1/32:22", "192.0.2.1:22", (22,)),
        ("172.23.10.0/24:23,22,23", "172.23.10.0/24:22,23", (22, 23)),
        ("10.0.0.0/255.0.0.0:5064", "10.0.0.0/8:5064", (5064,)),
        ("10.255.255.255:65535", "10.255.255.255:65535", (65535,)),
        ("100.64.0.0/10", "100.64.0.0/10", ()),
        ("198.18.0.1", "198.18.0.1", ()),
    ],
)
def test_parse_addresses(value: str, text: str, ports: tuple[int, ...]):
    grant = relay.parse(value)
    assert (grant.text, grant.name, grant.ports) == (text, None, ports)
    assert str(grant) == text == relay.key(value)


@pytest.mark.parametrize(
    "value",
    [
        "",
        ":22",
        "localhost",
        "127.0.0.1",
        "127.0.0.1/32:80",
        "127.0.0.1:80,81",
        "127.0.0.2:80",
        "127.1:80",
        "0.0.0.0",
        "0.0.0.0/0",
        "8.8.8.8",
        "11.0.0.1:22",
        "10.0.0.0/7",
        "172.15.0.0/16",
        "100.128.0.0/16",
        "192.0.1.0/24",
        "120.0.0.0/5",
        "169.254.1.2",
        "224.0.0.1",
        "255.255.255.255",
        "::1",
        "[fe80::1]:22",
        "10.0.0.1/24",
        "10.0.0.1:",
        "10.0.0.1:*",
        "10.0.0.1:0",
        "10.0.0.1:65536",
        "10.0.0.1:080",
        "10.0.0.1:22,,23",
        "10.0.0.1:22-23",
        "10.0.0.1:80\n",
        "10.0.0.1:80/../proxy",
        "10.1",
        "1234",
        "pmac_01",
        "-pmac",
        "pmac..diamond",
        "pmäc",
        "a" * 64,
        "pmac 01",
    ],
)
def test_invalid_grant(value: str):
    with (
        patch.object(relay.socket, "getaddrinfo", return_value=[]) as resolve,
        pytest.raises(ValueError),
    ):
        relay.parse(value)
    if value != "localhost":
        resolve.assert_not_called()


# Before the autouse fixture replaces it.
OWN_ADDRESSES = relay.own_addresses


@pytest.mark.parametrize("value", ["198.51.100.7", "198.51.100.7:22"])
def test_own_address_refused(value: str):
    with pytest.raises(ValueError, match="own address"):
        relay.parse(value)
    with (
        patch.object(relay.socket, "getaddrinfo", return_value=answers("198.51.100.7")),
        pytest.raises(ValueError, match="own address"),
    ):
        relay.parse("workstation")
    # A range around the host is granted; Forward refuses its own addresses.
    assert relay.parse("198.51.100.0/24:22").text == "198.51.100.0/24:22"


def test_public_refused():
    with (
        patch.object(
            relay.socket, "getaddrinfo", return_value=answers("10.0.0.1", "8.8.8.8")
        ),
        pytest.raises(ValueError, match="private"),
    ):
        relay.parse("mixed")


def test_own_addresses():
    rows: list[dict[str, Any]] = [
        {"ifname": "lo", "addr_info": [{"local": "127.0.0.1", "prefixlen": 8}]},
        {"ifname": "eth0", "addr_info": [{"local": "172.23.1.2", "prefixlen": 20}]},
        {"ifname": "eth1", "addr_info": []},
        {"ifname": "eth2"},
    ]
    with patch.object(relay.subprocess, "check_output", return_value=json.dumps(rows)):
        assert OWN_ADDRESSES() == [
            ipaddress.IPv4Network("127.0.0.1/32"),
            ipaddress.IPv4Network("172.23.1.2/32"),
        ]


def answers(*ips: str) -> list[Any]:
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 0)) for ip in ips]


def test_parse_host_name():
    with patch.object(
        relay.socket, "getaddrinfo", return_value=answers("10.1.2.3", "10.1.2.4") * 2
    ) as resolve:
        grant = relay.parse("PMAC-01:23,22")
    resolve.assert_called_once_with("pmac-01", None, socket.AF_INET, socket.SOCK_STREAM)
    assert grant.text == "pmac-01:22,23"
    assert str(grant) == "pmac-01:22,23 (10.1.2.3, 10.1.2.4)"
    assert grant.permits("10.1.2.4", 22)
    assert not grant.permits("10.1.2.4", 24)
    assert not grant.permits("10.1.2.5", 22)
    for bad in (answers(), answers("10.1.2.3", "127.0.0.1"), OSError("no name")):
        with (
            patch.object(relay.socket, "getaddrinfo", side_effect=[bad]),
            pytest.raises(ValueError),
        ):
            relay.parse("pmac-01")


def test_permits_whole_range():
    grant = relay.parse("172.23.10.0/24")
    assert grant.permits("172.23.10.255", 1)
    assert not grant.permits("172.23.11.0", 1)


def test_configure():
    grants = [
        relay.parse("172.23.10.0/24:22,23"),
        relay.parse("172.23.10.7"),
        relay.parse("10.9.9.9:5064"),
    ]
    with patch.object(relay.subprocess, "run") as run:
        relay.configure(1234, 4567, grants)
    args, kwargs = run.call_args
    assert args[0][:7] == ["podman", "unshare", "nsenter", "-t", "1234", "-n", "sh"]
    # The single address inside the range is not added twice.
    assert args[0][-2:] == ["10.9.9.9/32", "172.23.10.0/24"]
    assert kwargs["input"].splitlines()[:5] == [
        "table ip t3pod {}",
        "delete table ip t3pod",
        "table ip t3pod {",
        "chain out {",
        "type nat hook output priority -100; policy accept;",
    ]
    assert kwargs["input"].splitlines()[5:8] == [
        "ip daddr 172.23.10.0/24 tcp dport { 22, 23 } redirect to :4567",
        "ip daddr 172.23.10.7/32 meta l4proto tcp redirect to :4567",
        "ip daddr 10.9.9.9/32 tcp dport { 5064 } redirect to :4567",
    ]
    assert kwargs["check"]


def test_configure_none():
    with patch.object(relay.subprocess, "run") as run:
        relay.configure(1234, 4567, [])
    args, kwargs = run.call_args
    assert args[0][-2:] == [relay.APPLY, "sh"]
    assert "redirect" not in kwargs["input"]


def test_write_hosts():
    # Written by the agent: not UTF-8.
    current = f"127.0.0.1\tlocalhost\n10.0.0.1\told\t{relay.MARK}\n\xff\n"
    with patch.object(relay.socket, "getaddrinfo", return_value=answers("10.1.2.3")):
        grants = [relay.parse("pmac-01:22"), relay.parse("10.0.0.2")]
    with (
        patch.object(
            relay.subprocess, "check_output", return_value=current.encode("latin-1")
        ) as read,
        patch.object(relay.subprocess, "run") as run,
    ):
        relay.write_hosts("/hosts", grants)
    assert read.call_args.args[0] == ["podman", "unshare", "cat", "/hosts"]
    args, kwargs = run.call_args
    assert args[0] == ["podman", "unshare", "tee", "/hosts"]
    assert kwargs["input"] == (
        f"127.0.0.1\tlocalhost\n\ufffd\n10.1.2.3\tpmac-01\t{relay.MARK}\n"
    )


def grant(target: tuple[str, int]) -> relay.Grant:
    """A grant for a loopback fixture, which parse() refuses."""
    net = ipaddress.IPv4Network(target[0])
    return relay.Grant(f"{target[0]}:{target[1]}", None, (net,), (target[1],))


def loopback(_pid: int) -> socket.socket:
    return socket.create_server(("127.0.0.1", 0))


@contextmanager
def namespace(targets: dict[int, tuple[str, int]] | None = None):
    """Stand in for the container's namespace: a loopback listener, whose
    clients' original destinations come from ``targets`` by client port."""
    mapping = targets if targets is not None else {}

    def original(sock: socket.socket) -> tuple[str, int]:
        return mapping[sock.getpeername()[1]]

    with (
        patch.object(relay, "Endpoint") as identity,
        patch.object(
            relay.subprocess, "check_output", return_value="4321 /hosts\n"
        ) as inspect,
        patch.object(relay, "listen", side_effect=loopback),
        patch.object(relay, "configure") as configure,
        patch.object(relay, "write_hosts") as hosts,
        patch.object(relay, "original", side_effect=original),
    ):
        identity.return_value.state.return_value = b"t0"
        identity.return_value.started = b"t0"
        identity.return_value.cid = "a" * 64
        yield identity, inspect, configure, hosts


@contextmanager
def session() -> Generator[tuple[Path, relay.Control]]:
    with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
        folder = Path(tmp) / ("a" * 64)
        folder.mkdir()
        with relay.control(folder) as control, serving(control):
            yield folder, control


def dial(control: relay.Control, targets: dict[int, tuple[str, int]], target: Any):
    assert control.relay
    client = socket.socket()
    client.settimeout(3)
    client.bind(("127.0.0.1", 0))
    targets[client.getsockname()[1]] = target
    client.connect(control.relay.server_address)
    return client


def test_grants(capsys: pytest.CaptureFixture[str]):
    targets: dict[int, tuple[str, int]] = {}
    with (
        socket.create_server(("127.0.0.1", 0)) as fixture,
        namespace(targets) as (_, inspect, configure, hosts),
        patch.object(cli, "podman", return_value="true"),
        patch.object(cli, "Workspace") as workspace,
        session() as (folder, control),
    ):
        fixture.settimeout(3)
        target = fixture.getsockname()
        workspace.return_value.state = folder.parent
        workspace.return_value.current.return_value = folder.name
        assert cli.main(["tcp"]) == 0
        assert capsys.readouterr().out == "TCP grants: none\n"
        configure.assert_not_called()
        assert control.relay is None
        assert cli.main(["tcp", "--grant", "192.0.2.1:22,23"]) == 0
        assert capsys.readouterr().out == "TCP grants: 192.0.2.1:22,23\n"
        inspect.assert_called_once()
        assert control.relay
        port = control.relay.server_address[1]
        configure.assert_called_with(4321, port, [relay.parse("192.0.2.1:22,23")])
        hosts.assert_called_with("/hosts", [relay.parse("192.0.2.1:22,23")])
        # A loopback fixture as the device.
        control.grants[f"{target[0]}:{target[1]}"] = grant(target)
        with dial(control, targets, target) as client:
            with fixture.accept()[0] as peer:
                peer.settimeout(3)
                client.sendall(b"ping")
                assert peer.recv(4) == b"ping"
                peer.sendall(b"pong")
                assert client.recv(4) == b"pong"
                # Revoking another grant leaves this connection open.
                assert cli.main(["tcp", "--revoke", "192.0.2.1:23,22"]) == 0
                assert "192.0.2.1" not in capsys.readouterr().out
                configure.assert_called_with(4321, port, [grant(target)])
                client.sendall(b"more")
                assert peer.recv(4) == b"more"
                relay.request(folder, f"revoke {target[0]}:{target[1]}")
                assert peer.recv(1) == client.recv(1) == b""
        # Not granted, so no upstream connection is made.
        with dial(control, targets, target) as client:
            assert client.recv(1) == b""
        fixture.settimeout(0.2)
        with pytest.raises(TimeoutError):
            fixture.accept()
        inspect.assert_called_once()


def test_half_close():
    """A client that ends its request with a half-close, like nc, still gets
    the reply."""
    targets: dict[int, tuple[str, int]] = {}
    with (
        socket.create_server(("127.0.0.1", 0)) as fixture,
        namespace(targets),
        session() as (folder, control),
    ):
        fixture.settimeout(3)
        target = fixture.getsockname()
        relay.request(folder, "grant 192.0.2.1")
        control.grants["fixture"] = grant(target)
        with dial(control, targets, target) as client:
            client.sendall(b"status")
            client.shutdown(socket.SHUT_WR)
            with fixture.accept()[0] as peer:
                peer.settimeout(3)
                assert peer.recv(6) == b"status"
                assert peer.recv(1) == b""
                peer.sendall(b"ready")
            assert client.recv(5) == b"ready"
            assert client.recv(1) == b""


def test_silent_device_released():
    """A device that never closes after the workspace's side ends does not
    keep its connection slot."""
    targets: dict[int, tuple[str, int]] = {}
    with (
        socket.create_server(("127.0.0.1", 0)) as fixture,
        patch.object(relay, "LINGER", 0.2),
        namespace(targets),
        session() as (folder, control),
    ):
        fixture.settimeout(3)
        target = fixture.getsockname()
        relay.request(folder, "grant 192.0.2.1")
        control.grants["fixture"] = grant(target)
        with dial(control, targets, target) as client:
            with fixture.accept()[0] as peer:
                assert control.relay
                client.close()
                peer.settimeout(3)
                assert peer.recv(1) == b""
                # The device keeps its side open; the relay still ends it.
                for _ in range(50):
                    if not control.active:
                        break
                    time.sleep(0.05)
                assert not control.active


def test_direct_connection_refused():
    """A client that reaches the listener without the redirect has no
    original destination."""
    with (
        namespace() as _,
        patch.object(relay, "original", side_effect=OSError),
        session() as (folder, control),
    ):
        relay.request(folder, "grant 192.0.2.1")
        with dial(control, {}, None) as client:
            assert client.recv(1) == b""


def test_lifetime_change_clears_grants():
    with namespace() as (identity, *_), session() as (folder, control):
        relay.request(folder, "grant 192.0.2.1")
        identity.return_value.state.return_value = b""
        with pytest.raises(ValueError, match="lifetime"):
            relay.request(folder, "list")
        assert control.grants == {}
        assert control.relay is None


def test_unanswered_check_keeps_grants_and_only_removes():
    def listen(_pid: int, port: int = 0):
        # A separate loopback address stands in for the pod's namespace.
        return socket.create_server(("127.0.0.2", port))

    with loopback(0) as first, loopback(0) as second:
        ports = [s.getsockname()[1] for s in (first, second)]
    forward, reverse = f"{ports[0]}:{ports[0]}", f"127.0.0.1:{ports[1]}"
    with (
        namespace() as (identity, inspect, configure, hosts),
        patch.object(relay, "listen", side_effect=listen),
        session() as (folder, control),
    ):
        relay.request(folder, "grant 192.0.2.1")
        relay.request(folder, "grant 192.0.2.2")
        relay.request(folder, f"grant {reverse}")
        relay.request(folder, f"forward {forward}")
        state = identity.return_value.state
        grants = dict(control.grants)
        live, peer = socket.socketpair()
        with live, peer:
            control.active[live, peer] = ("192.0.2.1", 22)
            state.return_value = None
            for command in ("list", "forward", "grant 192.0.2.3", "forward 8001"):
                with pytest.raises(ValueError, match="Podman did not answer"):
                    relay.request(folder, command)
            # The answer can also stop coming after the first check, when the
            # container may have restarted with another PID.
            inspect.return_value = "9999 /other\n"
            for command in ("grant 127.0.0.1:8002", "forward 8001"):
                state.side_effect = [b"t0", None]
                with pytest.raises(ValueError, match="Podman did not answer"):
                    relay.request(folder, command)
            state.side_effect = None
            assert control.grants == grants and len(control.forwards) == 1
            assert list(control.reverse) == [reverse]
            assert control.relay
            assert (control.pid, control.hosts) == (4321, "/hosts")
            configure.reset_mock()
            hosts.reset_mock()
            reply = relay.request(folder, "revoke 192.0.2.2")
            assert "/etc/hosts may be stale" in reply
            live.sendall(b"open")
            assert peer.recv(4) == b"open"
            relay.request(folder, "revoke 192.0.2.1")
            assert peer.recv(1) == b""
            control.active.clear()
        assert relay.request(folder, f"revoke {reverse}") == "TCP grants: none"
        assert relay.request(folder, f"unforward {forward}") == "Forwards: none"
        assert not control.reverse
        configure.assert_not_called()
        hosts.assert_not_called()
        state.return_value = b"t0"
        assert relay.request(folder, "list") == "TCP grants: none"
        # The next private grant replaces the stale rules and names.
        assert relay.request(folder, "grant 192.0.2.4") == "TCP grants: 192.0.2.4"
        assert configure.call_args.args[2] == [relay.parse("192.0.2.4")]
        assert hosts.call_args.args[1] == [relay.parse("192.0.2.4")]


@pytest.mark.parametrize(
    "error",
    [
        subprocess.CalledProcessError(125, "podman"),
        subprocess.TimeoutExpired("podman", 30),
    ],
)
@pytest.mark.parametrize(
    "state, message, kept",
    [
        (b"", "lifetime changed", False),  # Removed since the first check.
        (None, "Podman did not answer", True),
        (b"t0", "podman", True),  # Still running: the inspection's own error.
    ],
)
def test_failed_inspection_clears_access_only_if_the_container_is_gone(
    error: Exception, state: bytes | None, message: str, kept: bool
):
    with loopback(0) as fixture:
        port = fixture.getsockname()[1]
    with namespace() as (identity, inspect, *_), session() as (folder, control):
        relay.request(folder, "grant 192.0.2.1")
        relay.request(folder, f"forward {port}")
        inspect.side_effect = error
        identity.return_value.state.side_effect = [b"t0", state]
        with pytest.raises(ValueError, match=message):
            relay.request(folder, "grant 127.0.0.1:8002")
        assert not control.reverse
        assert list(control.grants) == (["192.0.2.1"] if kept else [])
        assert bool(control.forwards) == (control.relay is not None) == kept


def test_revoke_after_an_unanswered_one_updates_the_container():
    with namespace() as (identity, _, configure, hosts), session() as (folder, _):
        relay.request(folder, "grant 192.0.2.1")
        relay.request(folder, "grant 192.0.2.2")
        identity.return_value.state.return_value = None
        relay.request(folder, "revoke 192.0.2.1")
        identity.return_value.state.return_value = b"t0"
        assert relay.request(folder, "revoke 192.0.2.2") == "TCP grants: none"
        assert configure.call_args.args[2] == hosts.call_args.args[1] == []


def test_unanswered_revoke_stays_revoked_through_stale_rules():
    targets: dict[int, tuple[str, int]] = {}
    with (
        loopback(0) as fixture,
        namespace(targets) as (identity, *_),
        session() as (folder, control),
    ):
        fixture.settimeout(0.2)
        relay.request(folder, "grant 192.0.2.1")
        target = fixture.getsockname()
        control.grants["fixture"] = grant(target)
        identity.return_value.state.return_value = None
        relay.request(folder, "revoke fixture")
        # The pod's rule still redirects to the relay, which refuses it.
        with dial(control, targets, target) as client:
            assert client.recv(1) == b""
        with pytest.raises(TimeoutError):
            fixture.accept()


@pytest.mark.parametrize(
    "command, answer, states",
    [
        ("grant 127.0.0.1:8002", "9999 /other\n", [b"t0", b"t1"]),
        ("grant 127.0.0.1:8002", "0 \n", [b"t0", None]),
        ("forward 8001", "", [b"t0", b"t1"]),
    ],
)
def test_change_found_at_the_second_check_clears_access(
    command: str, answer: str, states: list[bytes | None]
):
    with loopback(0) as fixture:
        port = fixture.getsockname()[1]
    with namespace() as (identity, inspect, *_), session() as (folder, control):
        relay.request(folder, "grant 192.0.2.1")
        relay.request(folder, f"forward {port}")
        inspect.return_value = answer
        identity.return_value.state.side_effect = states
        with pytest.raises(ValueError, match="lifetime"):
            relay.request(folder, command)
        assert control.grants == {} and control.relay is None
        assert not control.forwards and not control.reverse


@pytest.mark.parametrize(
    "command, value, sent",
    [
        ("tcp", "192.0.2.1", "revoke 192.0.2.1"),
        ("forward", "8001:8001", "unforward 8001:8001"),
    ],
)
def test_revoke_reaches_the_session_without_podman(
    tmp_path: Path, command: str, value: str, sent: str
):
    from t3_pod import runtime

    project = tmp_path / "project"
    project.mkdir()
    error = subprocess.CalledProcessError(125, "podman")
    args = [command, "--project", str(project)]
    with (
        patch.object(runtime, "STATE", tmp_path / "state"),
        patch.object(runtime, "podman", side_effect=error),
        patch.object(cli, "podman", side_effect=error),
        patch.object(relay, "request", return_value="done") as request,
    ):
        workspace = runtime.Workspace(project)
        workspace.record.write_text("a" * 64)
        for access in ([value] if command == "forward" else ["--grant", value], []):
            assert cli.main([*args, *access]) == 1
        request.assert_not_called()
        assert cli.main([*args, "--revoke", value]) == 0
        request.assert_called_once_with(workspace.state / ("a" * 64), sent)


def test_unanswered_check_before_first_grant():
    with namespace() as (identity, _, configure, _), session() as (folder, control):
        identity.return_value.state.side_effect = [b"t0", None]
        with pytest.raises(ValueError, match="Podman did not answer"):
            relay.request(folder, "grant 192.0.2.1")
        assert control.grants == {} and control.relay is None
        configure.assert_not_called()


def test_launch_grants():
    with (
        namespace() as (_, _, configure, hosts),
        tempfile.TemporaryDirectory(dir="/tmp") as tmp,
    ):
        folder = Path(tmp) / ("a" * 64)
        folder.mkdir()
        grants = (relay.parse("192.0.2.1"), relay.parse("192.0.2.0/24:22"))
        with relay.control(folder, grants) as control, serving(control):
            assert relay.request(folder, "list") == (
                "TCP grants: 192.0.2.1; 192.0.2.0/24:22"
            )
        assert configure.call_args.args[2] == list(grants)
        assert hosts.call_args.args[1] == list(grants)


def test_invalid_grant_state():
    with namespace() as (_, _, configure, _), session() as (folder, _):
        with pytest.raises(ValueError, match="Not granted"):
            relay.request(folder, "revoke 192.0.2.1")
        expected = relay.request(folder, "grant 192.0.2.1:22")
        calls = configure.call_count
        for bad in (
            "grant 192.0.2.1:22",
            "clear 192.0.2.1:22",
            "grant 127.0.0.1:2375",
            "revoke 192.0.2.1",
            "revoke 192.0.2.1:23",
            "grant 192.0.2.1:22 ",
            "grant",
        ):
            with pytest.raises(ValueError):
                relay.request(folder, bad)
            assert relay.request(folder, "list") == expected
        assert configure.call_count == calls
        assert relay.request(folder, "revoke 192.0.2.1:22") == "TCP grants: none"


def test_failed_configuration_keeps_grants():
    with namespace() as (_, _, configure, _), session() as (folder, _):
        relay.request(folder, "grant 192.0.2.1")
        configure.side_effect = subprocess.CalledProcessError(1, "nft")
        with pytest.raises(ValueError, match="nft"):
            relay.request(folder, "grant 192.0.2.2")
        assert relay.request(folder, "list") == "TCP grants: 192.0.2.1"


def test_connection_limit():
    targets: dict[int, tuple[str, int]] = {}
    with (
        socket.create_server(("127.0.0.1", 0)) as fixture,
        patch.object(relay, "LIMIT", 2),
        namespace(targets),
        session() as (folder, control),
        ExitStack() as stack,
    ):
        fixture.settimeout(3)
        target = fixture.getsockname()
        relay.request(folder, "grant 192.0.2.1")
        control.grants["fixture"] = grant(target)
        held = [stack.enter_context(dial(control, targets, target)) for _ in range(2)]
        # Handlers connect upstream in either order: match peers by a byte.
        peers: dict[bytes, socket.socket] = {}
        for n, client in enumerate(held):
            client.sendall(bytes([n]))
        for _ in held:
            peer = stack.enter_context(fixture.accept()[0])
            peer.settimeout(3)
            peers[peer.recv(1)] = peer
        assert set(peers) == {b"\0", b"\1"}
        # Refused at once, before any handler thread or upstream connection.
        with dial(control, targets, target) as client:
            assert client.recv(1) == b""
        held[0].close()
        assert peers[b"\0"].recv(1) == b""
        peers[b"\0"].close()
        # The handler releases its slot as it ends.
        for _ in range(50):
            with dial(control, targets, target) as client:
                client.sendall(b"x")
                with contextlib.suppress(TimeoutError, ConnectionError):
                    client.settimeout(0.1)
                    if client.recv(1) == b"":
                        time.sleep(0.05)
                        continue
            break
        with fixture.accept()[0] as peer:
            peer.settimeout(3)
            assert peer.recv(1) == b"x"


def test_own_address_in_range_refused_per_connection():
    targets: dict[int, tuple[str, int]] = {}
    with (
        socket.create_server(("127.0.0.1", 0)) as fixture,
        namespace(targets),
        session() as (folder, control),
    ):
        fixture.settimeout(0.5)
        target = fixture.getsockname()
        relay.request(folder, "grant 192.0.2.1")
        control.grants["fixture"] = grant(target)
        own = [ipaddress.IPv4Network("127.0.0.1/32")]
        with patch.object(relay, "own_addresses", return_value=own):
            with dial(control, targets, target) as client:
                assert client.recv(1) == b""
            with pytest.raises(TimeoutError):
                fixture.accept()


def test_failed_revoke_still_applies_on_host():
    with namespace() as (_, _, configure, _), session() as (folder, control):
        relay.request(folder, "grant 192.0.2.1")
        configure.side_effect = subprocess.CalledProcessError(1, "nft")
        with pytest.raises(ValueError, match="Revoked on the host"):
            relay.request(folder, "revoke 192.0.2.1")
        assert control.grants == {}


def test_hosts_failure_still_revokes():
    """The agent can break /etc/hosts; grants and revokes still apply."""
    targets: dict[int, tuple[str, int]] = {}
    with (
        socket.create_server(("127.0.0.1", 0)) as fixture,
        namespace(targets) as (_, _, _, hosts),
        session() as (folder, control),
    ):
        fixture.settimeout(3)
        target = fixture.getsockname()
        hosts.side_effect = subprocess.CalledProcessError(1, "tee")
        reply = relay.request(folder, "grant 192.0.2.1")
        assert reply.startswith("TCP grants: 192.0.2.1 (warning: /etc/hosts")
        control.grants["fixture"] = grant(target)
        with dial(control, targets, target) as client:
            with fixture.accept()[0] as peer:
                peer.settimeout(3)
                reply = relay.request(folder, "revoke fixture")
                assert reply.startswith("TCP grants: 192.0.2.1 (warning")
                assert peer.recv(1) == client.recv(1) == b""
        reply = relay.request(folder, "revoke 192.0.2.1")
        assert reply.startswith("TCP grants: none (warning")


@pytest.mark.parametrize(
    "args",
    [
        ["--project", "/fixture", "tcp"],
        ["tcp", "--grant", "192.0.2.1:5000", "--revoke", "192.0.2.1:5000"],
        ["tcp", "--gr", "192.0.2.1:5000"],
        ["tcp", "--allow", "example.org"],
        ["tcp", "--allow-ip", "192.0.2.1"],
        ["https", "--grant", "192.0.2.1:5000"],
        ["verify", "--allow-ip", "192.0.2.1"],
    ],
)
def test_tcp_option_order(args: list[str]):
    with patch.object(cli, "podman") as podman, pytest.raises(SystemExit) as exc:
        cli.main(args)
    assert exc.value.code == 2
    podman.assert_not_called()


@pytest.mark.parametrize("value", ["10.0.0.1:0", "pmac_01", "::1"])
def test_invalid_live_grant_is_not_sent(value: str):
    with (
        patch.object(cli, "podman", return_value="true"),
        patch.object(cli, "Workspace"),
        patch.object(relay, "request") as request,
    ):
        assert cli.main(["tcp", "--grant", value]) == 1
    request.assert_not_called()


@pytest.mark.parametrize("reply", [b"", b"TCP grants: none", b"Error: no\n"])
def test_invalid_grant_reply_stops_verify(tmp_path: Path, reply: bytes):
    with (
        patch.object(cli, "podman", return_value="true"),
        patch.object(cli, "Workspace") as workspace,
        patch.object(cli.subprocess, "call") as execute,
        patch.object(relay.socket, "socket") as client,
    ):
        workspace.return_value.state = tmp_path
        workspace.return_value.devcontainer = None
        workspace.return_value.current.return_value = "session"
        (tmp_path / "session").mkdir()
        stream = client.return_value.__enter__.return_value.makefile.return_value
        stream.__enter__.return_value = BytesIO(reply)
        assert cli.main(["verify"]) == 1
        execute.assert_not_called()


def test_launch_summary(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    project = tmp_path / "project"
    project.mkdir()
    with (
        patch.object(Path, "home", return_value=tmp_path),
        patch.object(cli, "podman", return_value="true"),
        patch.object(cli, "Workspace") as workspace,
        patch.object(cli, "workspace_image"),
        patch.object(cli, "launch", return_value=0) as launch,
        patch.object(relay.socket, "getaddrinfo", return_value=answers("10.1.2.3")),
    ):
        workspace.return_value.state = tmp_path
        workspace.return_value.devcontainer = None
        workspace.return_value.running.return_value = False
        args = ["shell", "--project", str(project), "-y", "--dedicated"]
        grants = [
            *args,
            "--allow-ip",
            "pmac-01:22,23",
            "--allow-ip",
            "10.2.0.0/16",
            "--forward",
            "8000",
            "--env-file",
            str(tmp_path / ".env"),
            "--no-gh-auth",
        ]
        assert cli.main(grants) == 0
        assert launch.call_args.args[1].tcp == (
            relay.parse("pmac-01:22,23"),
            relay.parse("10.2.0.0/16"),
        )
        out = capsys.readouterr().out
        assert "TCP to pmac-01:22,23 (10.1.2.3), connected from this host\n" in out
        assert "TCP to 10.2.0.0/16 on all ports, connected from this host\n" in out
        assert (
            "available to all host users" in out
            and "Agents can read all values in ~/.env" in out
        )
        assert cli.main(grants) == 0
        assert not capsys.readouterr().out
        assert cli.main([*grants, "--show-access"]) == 0
        assert "HTTPS destinations: Fully open" in capsys.readouterr().out
        with patch.object(relay.socket, "getaddrinfo", side_effect=OSError):
            assert cli.main(grants) == 1
            assert "Cannot resolve" in capsys.readouterr().err
        assert cli.main([*args, "--allow-ip", "127.0.0.1"]) == 1
        assert "one non-reserved port" in capsys.readouterr().err
        assert (
            cli.main(
                [
                    *args,
                    "--allow-ip",
                    "127.0.0.1:11434",
                    "--forward",
                    "8000",
                    "--allow",
                    "example.org:8443",
                ]
            )
            == 0
        )
        out = capsys.readouterr().out
        assert "TCP to 127.0.0.1:11434" in out
        assert "example.org:8443" in out
        assert "Pod 127.0.0.1:8000 available to all host users on 127.0.0.1:8000" in out
        assert cli.main(args) == 0
        assert launch.call_args.args[1].tcp == ()


def test_window_outlasts_a_slow_or_failing_podman():
    from t3_pod.endpoint import Endpoint

    def ran(code: int, out: bytes, err: bytes = b""):
        return subprocess.CompletedProcess([], code, out, err)

    misses = [
        subprocess.TimeoutExpired("podman", 5),
        OSError("cannot fork"),
        ran(125, b"", b"Error: database is locked\n"),
    ] * 5
    for last in (b"\n", b"t1\n"):  # stopped, then restarted
        answers = [ran(0, b"t0\n"), *misses, ran(0, b"t0\n"), ran(0, last)]
        with patch.object(subprocess, "run", side_effect=answers):
            endpoint = Endpoint("c" * 64)
            assert [endpoint.ended() for _ in misses] == [None] * len(misses)
            assert endpoint.ended() is None
            assert endpoint.ended() == "the T3 container stopped or restarted"


def test_connections_recover_after_a_slow_podman():
    from t3_pod.endpoint import Endpoint

    with (
        patch.object(Endpoint, "state", side_effect=[b"t0", None, b"t0", b"t0"]),
        patch.object(subprocess, "Popen") as popen,
    ):
        endpoint = Endpoint("c" * 64)
        with pytest.raises(ConnectionRefusedError):
            endpoint.connect()
        popen.assert_not_called()
        endpoint.connect().close()
        popen.assert_called_once()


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


@pytest.mark.parametrize(
    "value", ["0", "-1", "65536", "80:", ":80", "80:080", "80:1:2", "80\n", "80,fork"]
)
def test_invalid_mapping(value: str):
    with pytest.raises(ValueError):
        relay.mapping(value)


@pytest.mark.parametrize("port", [2375, 2376, 3773, 8181, 8182, 8183])
def test_reserved_loopback(port: int):
    with pytest.raises(ValueError):
        relay.parse(f"127.0.0.1:{port}")
    for value in (str(port), f"8000:{port}", f"{port}:8000"):
        with pytest.raises(ValueError):
            relay.mapping(value)


def test_publish_loopback(capsys: pytest.CaptureFixture[str]):
    upstream, peer = socket.socketpair()
    with (
        upstream,
        peer,
        namespace() as (identity, _, configure, _),
        patch.object(cli, "podman", return_value="true"),
        patch.object(cli, "Workspace") as workspace,
        session() as (folder, control),
    ):
        workspace.return_value.state = folder.parent
        workspace.return_value.current.return_value = folder.name
        identity.return_value.connect.return_value = upstream
        with loopback(0) as occupied:
            address = occupied.getsockname()
            value = f"8000:{address[1]}"
            assert cli.main(["forward", value]) == 1
            assert not control.forwards
        assert cli.main(["forward", value]) == 0
        assert cli.main(["forward"]) == 0
        assert capsys.readouterr().out == f"Forwards: {value}\n" * 2
        assert control.forwards[8000, address[1]].server_address == address
        with socket.create_connection(address, timeout=3) as client:
            peer.settimeout(3)
            client.sendall(b"ping")
            assert peer.recv(4) == b"ping"
            identity.return_value.connect.assert_called_once_with(8000)
            peer.sendall(b"pong")
            assert client.recv(4) == b"pong"
            assert cli.main(["forward", "--revoke", value]) == 0
            assert client.recv(1) == peer.recv(1) == b""
        assert not control.forwards
        configure.assert_not_called()
        with socket.create_server(address):
            pass


def test_reverse_loopback():
    # Separate loopback addresses stand in for separate namespaces.
    def pod_listener(pid: int, port: int):
        return socket.create_server(("127.0.0.2", port))

    with (
        loopback(0) as host,
        namespace() as (_, _, configure, hosts),
        patch.object(
            relay,
            "listen",
            side_effect=pod_listener,
        ) as listen,
        session() as (folder, control),
    ):
        host.settimeout(3)
        port = host.getsockname()[1]
        value = f"127.0.0.1:{port}"
        assert relay.request(folder, f"grant {value}") == f"TCP grants: {value}"
        listen.assert_called_once_with(4321, port)
        assert not control.permitted(host.getsockname())
        with pytest.raises(ValueError, match="already granted"):
            relay.request(folder, f"forward {port}:8888")
        with (
            socket.create_connection(("127.0.0.2", port), timeout=3) as client,
            host.accept()[0] as peer,
        ):
            peer.settimeout(3)
            client.sendall(b"ping")
            assert peer.recv(4) == b"ping"
            peer.sendall(b"pong")
            assert client.recv(4) == b"pong"
            assert relay.request(folder, f"revoke {value}") == "TCP grants: none"
            assert client.recv(1) == peer.recv(1) == b""
        assert not control.reverse
        configure.assert_not_called()
        hosts.assert_not_called()


def test_launch_forward_lifetime(tmp_path: Path):
    folder = tmp_path / ("a" * 64)
    folder.mkdir()
    with loopback(0) as fixture:
        address = fixture.getsockname()
        port = str(address[1])
    with (
        namespace() as (identity, *_),
        relay.control(folder, forwards=[port]) as control,
    ):
        assert control.apply("forward") == f"Forwards: {port}:{port}"
        with pytest.raises(ValueError, match="already forwarded"):
            control.apply(f"grant 127.0.0.1:{port}")
        identity.return_value.state.return_value = b""
        with pytest.raises(ValueError, match="lifetime"):
            control.apply("forward")
        assert not control.forwards
        with socket.create_server(address):
            pass


def test_reverse_listener_binds_requested_loopback_only():
    # Exercise the descriptor transfer in this test's own namespace.
    with loopback(0) as fixture:
        address = fixture.getsockname()
    with (
        patch.object(relay, "nsenter", return_value=[]),
        relay.listen(123, address[1]) as listener,
    ):
        assert listener.getsockname() == address


def test_socat_uses_inspected_container_and_requested_port():
    from t3_pod.engine import SOCAT

    with (
        patch.object(relay.Endpoint, "state", return_value=b"started"),
        patch.object(subprocess, "Popen") as run,
        relay.Endpoint("a" * 64).connect(8000),
    ):
        assert run.call_args.args[0] == [
            "podman",
            "exec",
            "-i",
            "a" * 64,
            *SOCAT,
            "-",
            "TCP:127.0.0.1:8000",
        ]


def test_busy_reverse_port():
    with (
        namespace(),
        session() as (folder, control),
        patch.object(
            relay, "listen", side_effect=subprocess.CalledProcessError(1, "x")
        ),
        pytest.raises(ValueError, match="Cannot listen on 127.0.0.1:11434"),
    ):
        relay.request(folder, "grant 127.0.0.1:11434")
    assert not control.reverse
