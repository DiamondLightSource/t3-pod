import socket
import tempfile
from contextlib import contextmanager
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
            with (
                patch.object(cli.control, "command", return_value=set()),
                patch.object(cli.subprocess, "call", return_value=0) as verify,
            ):
                assert cli.main(["verify"]) == 0
                verify.assert_called_once_with(
                    [
                        "podman",
                        "exec",
                        "--env",
                        "T3_POD_PYPI=deny",
                        folder.name,
                        "/usr/local/bin/verify-sandbox",
                    ]
                )
                assert "TCP grants: " + target in capsys.readouterr().out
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
